"""Local operator actions over an existing, workspace-scoped review database."""
import difflib
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock


def compute_signals(finding, paper=None):
    """Derive proactive scholarly integrity badges from verified notices and alternatives."""
    signals = []
    ntype = str(finding.get("noticeType") or "").lower()
    updates = (paper or {}).get("updated-by") or []
    has_correction = ntype in {"correction", "erratum", "corrigendum"} or any(
        isinstance(u, dict) and str(u.get("type") or "").lower() in {"correction", "erratum", "corrigendum"}
        for u in updates
    )
    if has_correction:
        signals.append("CORRECTION_ON_RECORD")
    reps = finding.get("replacements") or []
    if reps and any(re.search(r"replicat|reproduc|meta.analysis|systematic review|follow.up|cites target", f"{r.get('title','')} {r.get('note','')}", re.I) for r in reps):
        signals.append("REPLICATION_AVAILABLE")
    elif reps:
        signals.append("REPLICATION_AVAILABLE")
    if any(re.search(r"comment|critique|irregular|pubpeer|reply|reanaly", f"{r.get('title','')} {r.get('note','')}", re.I) for r in reps):
        signals.append("POST_PUBLICATION_COMMENTARY")
    if finding.get("inferredFrom"):
        signals.append("INFERRED_AUTHOR_YEAR")
    abstract = re.sub(r"<[^>]+>", " ", str((paper or {}).get("abstract") or ""))
    if abstract and finding.get("label") == "dependent":
        from .research import _stem_terms
        claim_terms = _stem_terms(finding.get("quote") or "")
        src_terms = _stem_terms(f"{' '.join((paper or {}).get('title') or [])} {abstract}")
        if len(claim_terms) >= 4 and not claim_terms.intersection(src_terms):
            signals.append("CLAIM_ABSTRACT_LOW_OVERLAP")
    return list(dict.fromkeys(signals))


def propose_rewrite(finding):
    """Propose a review-only diff for the original evidence line."""
    if finding.get("chunkMeta") or (finding.get("domain") and finding["domain"] != "scholarly"):
        original = finding.get("quote", "")
        if finding.get("safePatch") and not finding.get("chunkMeta"):
            return finding["safePatch"]
        return dict(kind="review", original=original, proposed=original, bibtex="", diff="")

    doi = str(finding.get("doi") or "")
    notice = str(finding.get("notice") or "")
    ntype = str(finding.get("noticeType") or "editorial notice")
    original = " ".join(str(finding.get("quote") or "").splitlines()).strip()
    path = str(finding.get("path") or "notebook.md")
    line = int(finding.get("line") or 1)
    reps = finding.get("replacements") or []
    bib_entry = ""
    if reps:
        top = reps[0]
        rdoi = str(top.get("doi") or "")
        rtitle = str(top.get("title") or rdoi)
        ryear = str(top.get("year") or "verified")
        cite_key = "mm_" + re.sub(r"[^a-z0-9]", "", rdoi)[-10:]
        proposed = original
        if doi in proposed.lower():
            proposed = re.sub(re.escape(doi), rdoi, proposed, flags=re.I)
            proposed += f" [Verified replacement for retracted {doi} (notice {notice}): \"{rtitle}\" ({ryear})]"
        else:
            proposed += f" [Replace {doi} (retracted, notice {notice}) with verified follow-up: \"{rtitle}\" ({ryear}) https://doi.org/{rdoi} (@{cite_key})]"
        proposed = re.sub(r"\brelies on (?:the|this) study\b", "builds cautiously on the replacement study", proposed, flags=re.I)
        proposed = re.sub(r"\brely on (?:the|this) study\b", "cite the replacement study", proposed, flags=re.I)
        bib_entry = f"@article{{{cite_key},\n  title={{{rtitle}}},\n  year={{{ryear if ryear.isdigit() else '2024'}}},\n  doi={{{rdoi}}}\n}}"
        kind = "replace"
    else:
        proposed = original + f" *(Editorial caveat: {doi} carries a {ntype} [{notice}]; verify independent support before relying on its empirical findings.)*"
        kind = "caveat"
    diff_lines = list(difflib.unified_diff([original], [proposed], fromfile=f"a/{path}", tofile=f"b/{path}", lineterm=""))
    if len(diff_lines) >= 3 and diff_lines[2].startswith("@@"):
        diff_lines[2] = f"@@ -{line},1 +{line},1 @@"
    return dict(kind=kind, original=original, proposed=proposed, bibtex=bib_entry, diff="\n".join(diff_lines))


def generate_patch(state, finding_id=None):
    """Build combined unified diff + BibTeX addendum across open actionable findings."""
    ws = audit(state)["workspace"]
    chunks, bibs = [], []
    for f in ws.get("findings") or []:
        if finding_id and f.get("id") != finding_id:
            continue
        if f.get("label") == "historical" or f.get("risk") == "REINSTATED" or f.get("unverified") or f.get("chunkMeta"):
            continue
        patch = f.get("safePatch") or propose_rewrite(f)
        if patch.get("diff") and patch["diff"] not in chunks:
            chunks.append(patch["diff"])
        if patch.get("bibtex"):
            bibs.append(patch["bibtex"])
    return "\n\n".join(chunks), "\n\n".join(dict.fromkeys(bibs))

def _core_evidence(raw):
    data=json.loads(raw)
    data.pop("unverified",None)
    data.pop("line",None)
    data.pop("safePatch",None)
    return json.dumps(data,sort_keys=True)

def _clean_md(text):
    return re.sub(r"[<>\x00-\x1f\`]", " ", " ".join(str(text or "").splitlines())).strip()

def audit(state):
    path=state.resolve()/"review.sqlite3"
    trace_file=state/"trace.jsonl"
    events=[json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines() if line] if trace_file.exists() else []
    status="stopped" if (state/"STOP").exists() else "idle"
    if not path.exists():
        return {"workspace":{"status":status,"run":None,"queueDigest":None,"findings":[],"events":events,"report":{}}}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        reviewed=dict(db.execute("SELECT id,evidence FROM reviewed")) if "reviewed" in tables else {}
        findings=[dict(json.loads(body),id=hashlib.sha256(key.encode()).hexdigest(),done=key in reviewed and _core_evidence(reviewed[key])==_core_evidence(body)) for key,body in db.execute("SELECT id,finding FROM findings ORDER BY id")]
        row=db.execute("SELECT body FROM report").fetchone() if "report" in tables else None
        report=json.loads(row[0]) if row else {}
    return {"workspace":{"status":"stopped" if (state/"STOP").exists() else "complete","run":report.get("run"),"queueDigest":report.get("queueDigest"),"findings":findings,"events":events,"report":report}}

def mark(state, finding_id, done):
    from .agent import stop_check
    with FileLock(state/"run.lock",timeout=0), closing(sqlite3.connect((state.resolve()/"review.sqlite3").as_uri()+"?mode=rw",uri=True)) as db, db:
        stop_check(state)
        db.execute("CREATE TABLE IF NOT EXISTS reviewed (id TEXT PRIMARY KEY,evidence TEXT)")
        for key,body in db.execute("SELECT id,finding FROM findings"):
            if hashlib.sha256(key.encode()).hexdigest()==finding_id:
                if done:db.execute("INSERT OR REPLACE INTO reviewed VALUES (?,?)",(key,_core_evidence(body)))
                else:db.execute("DELETE FROM reviewed WHERE id=?",(key,))
                return
        raise ValueError("Unknown finding ID")

def enforce_stop(state):
    # The watchdog can terminate only this process. SQLite releases its lock and
    # rolls back any incomplete transaction when the operating system closes it.
    def monitor():
        while True:
            if (state/"STOP").exists():
                try:
                    if state.exists():
                        payload=(json.dumps({"time":time.time(),"run":None,"event":"stopped","reason":"STOP present"})+"\n").encode("utf-8")
                        fd=os.open(str(state/"trace.jsonl"),os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o644)
                        try:
                            os.write(fd,payload)
                        finally:
                            os.close(fd)
                except OSError:
                    pass
                os._exit(130)
            time.sleep(.1)
    threading.Thread(target=monitor,daemon=True).start()

def sidecars(state, folder, destination):
    if destination.is_symlink():
        raise ValueError("Sidecar destination cannot be a symlink")
    dest=destination.resolve()
    notebook_root=folder.resolve()
    if dest==notebook_root or notebook_root in dest.parents:
        raise ValueError("Select a dedicated sidecar directory outside the notebook")
    dest.mkdir(parents=True,exist_ok=True)
    report=audit(state)["workspace"]
    if not report["findings"] or not report.get("run"):
        return None
    # Each run writes a new artifact exclusively. An existing file is never replaced.
    path=dest/("marginmolt-"+report["run"]+".md")
    lines=[]
    for f in report["findings"]:
        risk=str(f.get("risk","Review"))
        callout="[!note]" if risk in ("HISTORICAL","REINSTATED") else "[!danger]"
        lines.extend(["> "+callout+" "+_clean_md(risk)+" · "+_clean_md(f["path"])+":"+str(f["line"]),
                      "> "+_clean_md(f.get("riskExplanation","Check editorial notice.")),
                      "> Record: "+_clean_md(f.get("sourceUrl") or f["doi"]) if f.get("domain") not in (None,"scholarly")
                      else "> Paper: https://doi.org/"+f["doi"]+" | Notice: https://doi.org/"+f["notice"]])
        for r in f.get("replacements",[]):
            if r.get("version"):
                lines.append("> Checked upgrade: "+_clean_md(r["targetId"]))
            elif r.get("doi"):
                lines.append("> Candidate replacement: "+_clean_md(r.get("title",""))+" (https://doi.org/"+r["doi"]+")")
        lines.append("")
    if (state/"STOP").exists():raise InterruptedError("STOP present")
    with path.open("x",encoding="utf-8") as out:out.write("\n".join(lines))
    return path


def _validate_webhook_url(url):
    from urllib.parse import urlsplit
    import ipaddress
    parts = urlsplit(str(url or "").strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Webhook URL must use HTTPS without embedded credentials")
    host = parts.hostname.lower()
    if host in {"localhost"} or host.endswith((".local", ".internal")):
        raise ValueError("Private webhook hostnames are rejected")
    try:
        addr = ipaddress.ip_address(host.strip("[]"))
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
            raise ValueError("Private or loopback webhook IP addresses are rejected")
    except ValueError as err:
        if "rejected" in str(err):
            raise
    return parts.geturl(), host


def format_webhook_payload(host, workspace_data):
    """Build Slack, Discord, or generic MarginMolt webhook JSON payload."""
    findings = workspace_data.get("findings") or []
    open_items = [f for f in findings if f.get("label") != "historical" and not f.get("done")]
    crit = sum(1 for f in open_items if f.get("risk") == "CRITICAL")
    headline = f"MarginMolt Alert: {len(open_items)} open passage reviews ({crit} CRITICAL)"
    lines = [f"- `{f.get('risk','REVIEW')}` {f.get('path')}:{f.get('line')} (`{f.get('doi')}`)" for f in open_items[:6]]
    summary = "\n".join([headline, *lines]) if lines else "MarginMolt check complete: 0 open risky passages."
    if "slack.com" in host:
        return {"text": headline, "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": summary}}]}
    if "discord" in host:
        return {"content": headline, "embeds": [{"title": headline, "description": "\n".join(lines) or "No open issues.", "color": 11805464 if crit else 1648697}]}
    return {"event": "marginmolt.scan", "open": len(open_items), "critical": crit, "summary": summary, "findings": open_items[:10]}


def deliver_webhook(webhook_url, workspace_data, session=None):
    """Send operator-configured webhook alerts without following redirects."""
    import requests as _req
    url, host = _validate_webhook_url(webhook_url)
    payload = format_webhook_payload(host, workspace_data)
    client = session or _req
    resp = client.post(url, json=payload, timeout=(4, 8), allow_redirects=False)
    resp.raise_for_status()
    return resp.status_code


def status_summary(state):
    """Return a structured plain-text summary of workspace health and findings."""
    ws = audit(state)["workspace"]
    findings = ws.get("findings") or []
    report = ws.get("report") or {}
    open_items = [f for f in findings if f.get("label") != "historical" and not f.get("done")]
    crit = sum(1 for f in open_items if f.get("risk") == "CRITICAL")
    done = sum(1 for f in findings if f.get("label") != "historical" and f.get("done"))
    hist = sum(1 for f in findings if f.get("label") == "historical")
    stop_events = [e for e in ws.get("events", []) if e.get("event") == "stopped"]
    lines = [
        f"Status:   {ws['status'].upper()} (run: {ws.get('run') or 'none'})",
        f"Queue:    {len(open_items)} open ({crit} CRITICAL) · {done} reviewed · {hist} historical",
        f"Chains:   {len(report.get('chains') or [])} bibliography paths · {len(report.get('unresolved') or [])} unresolved",
    ]
    for f in open_items[:5]:
        sigs = f" [{' '.join(f.get('signals') or [])}]" if f.get('signals') else ""
        lines.append(f"  - [{f.get('risk','REVIEW')}] {f.get('path')}:{f.get('line')} -> {f.get('doi')}{sigs}")
    if stop_events:
        last_stop = stop_events[-1]
        lines.append(f"Last stop: {last_stop.get('reason', 'operator halt')}")
    return "\n".join(lines)
