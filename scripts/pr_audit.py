"""GitHub Pull Request citation integrity auditor.

Scans added/modified lines in Markdown, LaTeX, and BibTeX diffs against verified Crossref
editorial relations and emits structured PR review comments plus GitHub suggestion blocks.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from marginmolt.model import Reader
from marginmolt.operator import compute_signals, propose_rewrite
from marginmolt.research import Investigation, editorial
from marginmolt.sources import DOI, Crossref, EvidenceError, identifier


def parse_unified_diff(diff_text):
    """Return [(path, line_no, text)] for added lines in supported manuscript files."""
    findings = []
    cur_file = None
    cur_line = 0
    supported = (".md", ".markdown", ".tex", ".bib", ".jsonl", "package.json", "requirements.txt", "pyproject.toml", "dockerfile", ".yml", ".yaml")
    for raw in diff_text.splitlines():
        if raw.startswith("+++ b/"):
            path = raw[6:].strip()
            cur_file = path if path.lower().endswith(supported) else None
            continue
        if cur_file is None:
            continue
        hunk = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if hunk:
            cur_line = int(hunk.group(1))
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            findings.append((cur_file, cur_line, raw[1:]))
            cur_line += 1
        elif not raw.startswith("-"):
            cur_line += 1
    return findings


def audit_diff(diff_text, snapshot=None, reader=None):
    """Audit added citations in a unified diff and return summary + PR review comments."""
    added = parse_unified_diff(diff_text)
    src = Crossref(snapshot)
    inv = Investigation(src, lambda: None)
    reader = reader or Reader()
    comments = []
    unresolved = []
    seen_targets = {}
    try:
        from marginmolt.domains import bridge
        documents=[]
        for idx,(path,line_no,content) in enumerate(added):
            base = Path(path).name or "patch.md"
            filename = str(idx) + "/" + base
            text = content
            if path.endswith("package.json"):
                pins = dict(re.findall(r'"([@\w./-]+)"\s*:\s*"([~^]?\d+(?:\.\d+){1,3})"', content))
                if not pins:
                    continue
                text = json.dumps({"dependencies": pins})
            elif path.endswith("pyproject.toml") and not re.search(r"==\d", content):
                continue
            documents.append({"text": text, "filename": filename})
        if documents:
            audited=bridge({"domains":["software","clinical","regulatory","rag"],"documents":documents},inv)
            for item in audited["findings"]:
                path,line_no,original=added[int(re.match(r"\d+", item["path"])[0])]
                if item["label"]=="historical":continue
                item.update(path=path,line_no=line_no,line=line_no,quote=original)
                body=f"**MarginMolt · {item['risk']}** (`{item['label']}` · {item['noticeType']})\n- Source: {item['sourceUrl'] or item['targetId']}"
                if item.get("reason"):
                    body+=f"\n- Detail: {item['reason']}"
                if item.get("fixed") and "```" not in original and not path.endswith(".jsonl"):
                    suggested = None
                    if path.endswith("package.json"):
                        name, version = item["targetId"].removeprefix("pkg:npm/").rsplit("@", 1)
                        pin = re.compile(r'("' + re.escape(name) + r'"\s*:\s*"[~^]?)' + re.escape(version) + r'(?=")')
                        if len(pin.findall(original)) == 1:
                            suggested = pin.sub(lambda m: m[1] + item["fixed"], original)
                    elif item["safePatch"]["diff"]:
                        suggested = item["safePatch"]["proposed"]
                    if suggested:
                        body += "\n\n```suggestion\n" + suggested + "\n```"
                comments.append(dict(path=path,line=line_no,side="RIGHT",risk=item["risk"],doi=item["doi"],body=body))
            unresolved.extend(audited["unresolved"])
        for path, line_no, content in added:
            ids = list(dict.fromkeys(identifier(m) for m in DOI.findall(content)))
            for pm in re.findall(r"\bPMID:\s*(\d{1,9})\b|pubmed\.ncbi\.nlm\.nih\.gov/(\d{4,9})", content, re.I):
                val = next((x for x in pm if x), "")
                if val:
                    ids.append("pmid:" + val)
            for ax in re.findall(r"(?:\barxiv:\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(?:v\d+)?\b", content, re.I):
                ids.append("arxiv:" + ax)
            for raw_id in dict.fromkeys(ids):
                try:
                    resolved = inv.resolve(raw_id) if raw_id.startswith(("pmid:", "arxiv:", "10.1101/")) else [raw_id]
                except Exception as err:
                    unresolved.append({"path": path, "line": line_no, "doi": raw_id, "reason": str(err)})
                    continue
                for doi in resolved:
                    if not DOI.fullmatch(doi):
                        continue
                    try:
                        if doi not in seen_targets:
                            seen_targets[doi] = (list(src.notices(doi)), src.get(doi))
                        notices, paper = seen_targets[doi]
                    except EvidenceError as err:
                        unresolved.append({"path": path, "line": line_no, "doi": doi, "reason": str(err)})
                        continue
                    if not notices:
                        continue
                    label, _ = reader.assess(content, target={"doi": doi, "title": paper.get("title", [])})
                    for notice in notices:
                        meta = editorial(src, doi, notice, label, content)
                        if meta["risk"] == "REINSTATED" or label == "historical":
                            continue
                        reps = inv.replacements(doi) if label == "dependent" else []
                        fdoc = dict(path=path, line=line_no, doi=doi, notice=notice, quote=content, label=label, replacements=reps, **meta)
                        signals = compute_signals(fdoc, paper)
                        patch = propose_rewrite(fdoc)
                        lines = [
                            f"**MarginMolt · {meta['risk']}** (`{label}` use of retracted/concerned `{doi}`)",
                            f"- Notice: https://doi.org/{notice} ({meta['noticeType']}: {meta['retractionReason']})",
                        ]
                        if signals:
                            lines.append(f"- Signals: `{'`, `'.join(signals)}`")
                        if reps:
                            top = reps[0]
                            lines.append(f"- Verified non-retracted replacement: [{top['title']}](https://doi.org/{top['doi']}) ({top.get('year') or 'verified'}, {top.get('citations', 0)} citations)")
                        if not path.lower().endswith(".bib"):
                            lines.extend(["", "```suggestion", patch["proposed"], "```"])
                        comments.append({"path": path, "line": line_no, "side": "RIGHT", "risk": meta["risk"], "doi": doi, "body": "\n".join(lines)})
    finally:
        src.session.close()
    md_lines = [f"## MarginMolt PR Integrity Audit — {len(comments)} actionable finding(s)", ""]
    if comments:
        md_lines.extend(["| File | Line | Risk | Target DOI | Summary |", "|---|---:|---|---|---|"])
        for c in comments:
            md_lines.append(f"| `{c['path']}` | {c['line']} | **{c['risk']}** | `{c['doi']}` | Notice flagged |")
    else:
        md_lines.append("No retracted or concerning citations introduced in added diff lines.")
    if unresolved:
        md_lines.extend(["", f"Unresolved targets ({len(unresolved)}): " + ", ".join(u["doi"] for u in unresolved)])
    return {"comments": comments, "unresolved": unresolved, "markdown": "\n".join(md_lines)}


def main():
    parser = argparse.ArgumentParser(description="Audit git diff citations for retracted works and emit PR comments.")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--diff-file", type=Path, help="Read unified diff from file instead of invoking git diff")
    parser.add_argument("--snapshot", type=Path, help="Optional Crossref JSON snapshot")
    parser.add_argument("--out", type=Path, help="Write Markdown PR summary")
    parser.add_argument("--json", type=Path, help="Write GitHub review comments JSON")
    args = parser.parse_args()
    if args.diff_file:
        diff_text = args.diff_file.read_text(encoding="utf-8-sig")
    else:
        proc = subprocess.run(["git", "diff", "--unified=0", f"{args.base}..{args.head}"], capture_output=True, text=True, check=True)
        diff_text = proc.stdout
    report = audit_diff(diff_text, args.snapshot)
    if args.out:
        args.out.write_text(report["markdown"] + "\n", encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps(report["comments"], indent=2) + "\n", encoding="utf-8")
    print(report["markdown"])
    return 1 if any(c["risk"] == "CRITICAL" for c in report["comments"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
