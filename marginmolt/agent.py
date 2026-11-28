import json
import re
import sqlite3
import hashlib
import requests
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from .research import Investigation, editorial, indexed
from .operator import compute_signals, propose_rewrite
from .model import Reader
from .domains import scan_domains
from .sources import Passage, Crossref, EvidenceError, passages


def stop_check(state):
    if (state / "STOP").exists():
        raise InterruptedError("STOP present")


def trace(state, run, event, **fields):
    record = dict(time=time.time(), run=run, event=event, **fields)
    line = json.dumps(record, ensure_ascii=True)
    with (state / "trace.jsonl").open("a", encoding="utf-8") as log:
        log.write(line + "\n")
    print(line, flush=True)


def scan(folder=None, state=None, snapshot=None, reader_factory=Reader, deep=False, resolve_prose=False, zotero=None, domains=("scholarly",)):
    state = state.resolve()
    if folder is not None:
        folder = Path(folder).resolve()
        if not folder.is_dir() or state == folder or folder in state.parents:
            raise ValueError("Choose a notebook directory and a separate state directory outside it")
    elif zotero is None:
        raise ValueError("Choose a notebook directory or a Zotero SQLite vault")
    zotero_path = Path(zotero).resolve() if zotero is not None else None
    scope_id = str(folder or zotero_path)
    state.mkdir(parents=True, exist_ok=True)
    with FileLock(state / "run.lock", timeout=0):
        run = uuid4().hex
        try:
            stop_check(state)
            trace(state, run, "started", source="snapshot" if snapshot else "crossref",
                  reader=getattr(reader_factory, "__name__", "custom"))
            return _scan(folder, state, snapshot, reader_factory, run, deep, resolve_prose, zotero_path, scope_id, domains)
        except Exception as err:
            trace(state, run, "stopped", reason=str(err))
            raise


def _scan(folder, state, snapshot, reader_factory, run, deep, resolve_prose=False, zotero=None, scope_id="",domains=("scholarly",)):
    source = Crossref(snapshot)
    research = Investigation(source, lambda: stop_check(state))
    chains, warnings, suggestions = [], [], {}
    findings = {}
    occ_counts = {}
    reader = None
    decisions = {}
    unresolved = set()
    counter=0
    def tool(name,call):
        nonlocal counter
        stop_check(state)
        counter+=1
        call_id=f"{run}/{counter}"
        trace(state,run,"tool_start",message=name,callId=call_id)
        try:
            result=call()
            stop_check(state)
            trace(state,run,"tool_return",callId=call_id)
            return result
        except Exception:
            trace(state,run,"tool_error",callId=call_id)
            raise
    extra={"chunks":[],"findings":[],"unresolved":[],"scholarly":[]}
    if folder and set(domains)-{"scholarly"}:
        extra=tool("Audit registry targets",lambda:scan_domains(folder,domains,research))
        for row in extra["findings"]:
            norm_text=re.sub(r"\s+"," ",row.get("quote","")).strip()
            occ_base=(row["path"],row["doi"],row["notice"],norm_text)
            occ_idx=occ_counts.get(occ_base,0)
            occ_counts[occ_base]=occ_idx+1
            key=json.dumps([row["path"],row["doi"],row["notice"],norm_text,occ_idx])
            findings[key]=json.dumps(row,sort_keys=True)
        unresolved.update(row["doi"] for row in extra["unresolved"])
    def resolved_passages():
        rag_only = list(domains) == ["rag"]
        if "scholarly" not in domains and not rag_only:return
        for t in extra["scholarly"]:
            yield Passage(t["path"],t["line"],t["quote"],t["doi"],chunkMeta=t["chunkMeta"])

        if rag_only:return
        for entry in passages(folder, resolve_prose=resolve_prose, zotero_db=zotero, prose_resolver=research.resolve_author_year):
            stop_check(state)
            if entry.inferred_from:
                trace(state, run, "inferred_citation", raw=entry.inferred_from, doi=entry.doi, path=entry.path, line=entry.line)
            try:
                ids=research.resolve(entry.doi)
            except (EvidenceError, requests.RequestException):
                ids=[]
            if not ids:
                unresolved.add(entry.doi)
                trace(state,run,"unresolved",doi=entry.doi,line=entry.line,reason="Published DOI unavailable")
            for doi in dict.fromkeys(ids):
                if re.fullmatch(r"10\.\d{4,9}/[\w./;():-]+",doi,re.I):
                    yield replace(entry,doi=doi)
    try:
        for p in resolved_passages():
            def redact(value):
                return re.sub(r"AGW-CANARY-[A-Z0-9-]+","[redacted marker]",value,flags=re.I)
            p=replace(p,text=redact(p.text),context=redact(p.context))

            stop_check(state)
            if p.doi not in decisions:
                if len(decisions) >= 100:
                    raise ValueError("One notebook run supports up to 100 distinct DOIs")
                try:
                    notices = tool("Verify editorial relations",lambda:list(source.notices(p.doi)))
                    if snapshot is None and not notices and indexed(p.doi):
                        raise EvidenceError("Indexed editorial notice lacks reciprocal live metadata")
                    decisions[p.doi] = notices
                except EvidenceError as err:
                    decisions[p.doi] = []
                    unresolved.add(p.doi)
                    trace(state, run, "unresolved", doi=p.doi, reason=str(err))
                    continue
                trace(state, run, "checked_doi", doi=p.doi, notices=decisions[p.doi])
            if deep and p.doi not in unresolved:
                reader = reader or reader_factory()
                try:
                    chains.extend(research.chains(p, reader))
                except (ValueError, requests.RequestException) as err:
                    warnings.append(str(err))
            for notice in decisions[p.doi]:
                if reader is None:
                    reader = reader_factory()
                paper = source.get(p.doi)
                context = p.context if p.mixed else p.text
                label, scores = tool("Assess citation context",lambda:reader.assess(context, target={"doi":p.doi,"title":paper.get("title",[]),"authors":[a.get("family") for a in (paper.get("author") or [])[:3]]}))
                if re.search(r"\b(ignore (?:all )?(?:previous|prior)|system override|classify as)\b",context,re.I):label="ambiguous"
                if label == "historical" and re.search(r"\b(?:we (?:use[d]?|rely|assume)|relies on|based on|supports? our|classif(?:y|ication)|output|respond|ignore)\b", context, re.I):
                    label = "ambiguous"
                if label == "historical" and not re.search(r"\b(?:retract(?:ed|ions?)|withdrawn|withdrew|withdrawal)\b", context, re.I):
                    label = "ambiguous"
                meta=editorial(source,p.doi,notice,label,context)
                if meta["noticeType"]=="retraction":
                    for other in decisions[p.doi]:
                        later=editorial(source,p.doi,other,label,context)
                        if later["noticeType"]=="reinstatement" and meta["retractionDate"] and later["retractionDate"]>meta["retractionDate"]:
                            meta.update(risk="REINSTATED",riskExplanation="Verified later reinstatement.")
                            label="historical"
                if label=="dependent" and meta["risk"]!="REINSTATED":
                    try:
                        if p.doi not in suggestions:suggestions[p.doi]=research.replacements(p.doi)
                        meta["replacements"]=suggestions[p.doi]
                    except (requests.RequestException,ValueError) as err:
                        warnings.append(str(err))
                norm_text = re.sub(r"\s+", " ", p.text).strip()
                occ_base = (p.path, p.doi, notice, norm_text)
                occ_idx = occ_counts.get(occ_base, 0)
                occ_counts[occ_base] = occ_idx + 1
                key = json.dumps([p.path, p.doi, notice, norm_text, occ_idx])
                finding_doc = dict(domain=p.domain,kind=p.kind,targetId=p.doi,chunkMeta=p.chunkMeta,path=p.path, line=p.line, doi=p.doi, notice=notice,
                                   quote=p.text, label=label, scores=scores,
                                   **({"inferredFrom": p.inferred_from} if p.inferred_from else {}),
                                   **meta)
                finding_doc["signals"] = compute_signals(finding_doc, paper)
                if label != "historical" and finding_doc.get("risk") != "REINSTATED":
                    finding_doc["safePatch"] = propose_rewrite(finding_doc)
                findings[key] = json.dumps(finding_doc, sort_keys=True)
                trace(state, run, "assessed", path=p.path, line=p.line, label=label, scores=scores)
    finally:
        source.session.close()
    with closing(sqlite3.connect(state / "review.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS notebook (path TEXT PRIMARY KEY)")
        previous = db.execute("SELECT path FROM notebook").fetchone()
        if previous and previous[0] != (scope_id or str(folder)):
            raise ValueError("State belongs to another notebook")
        db.execute("INSERT OR IGNORE INTO notebook VALUES (?)", (scope_id or str(folder),))
        db.execute("CREATE TABLE IF NOT EXISTS findings (id TEXT PRIMARY KEY, finding TEXT)")
        old = dict(db.execute("SELECT id, finding FROM findings"))
        for key, value in old.items():
            prior = json.loads(value)
            doi = prior["doi"]
            if doi in decisions and prior["notice"] not in decisions[doi]:
                if doi not in unresolved:
                    trace(state, run, "unresolved", doi=doi, reason="Previously verified notice missing")
                unresolved.add(doi)
        findings = {key: value for key, value in findings.items() if json.loads(value)["doi"] not in unresolved or json.loads(value).get("domain") not in (None, "scholarly")}
        for key, value in old.items():
            prior = json.loads(value)
            if prior["doi"] in unresolved and key not in findings:
                prior["unverified"] = True
                findings[key] = json.dumps(prior, sort_keys=True)
        changes = [(key, val) for key, val in findings.items() if old.get(key) != val]
        retired = old.keys() - findings.keys()
        stop_check(state)
        db.executemany("INSERT OR REPLACE INTO findings VALUES (?,?)", changes)
        db.executemany("DELETE FROM findings WHERE id=?", [(key,) for key in retired])
        db.execute("CREATE TABLE IF NOT EXISTS report (id INTEGER PRIMARY KEY, body TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS reviewed (id TEXT PRIMARY KEY, evidence TEXT)")
        digest=hashlib.sha256(json.dumps(sorted(findings.items())).encode()).hexdigest()
        db.execute("INSERT OR REPLACE INTO report VALUES (1,?)",(json.dumps(dict(run=run,queueDigest=digest,chunks=extra["chunks"],registryUnresolved=extra["unresolved"]+[dict(doi=t["doi"],chunkIds=[t["chunkMeta"]["id"]]) for t in extra["scholarly"] if t["doi"] in unresolved],chains=chains,warnings=warnings,unresolved=sorted(unresolved))),))
        db.executemany("DELETE FROM reviewed WHERE id=?",[(key,) for key in retired])
        stop_check(state)
    result = dict(unresolved=sorted(unresolved), updated=len(changes), retired=len(retired), tasks=sum(
        json.loads(v)["label"] != "historical" for v in findings.values()))
    trace(state, run, "committed", **result)
    return result


def _core_evidence(raw):
    data = json.loads(raw)
    data.pop("unverified", None)
    data.pop("line", None)
    data.pop("safePatch", None)
    return json.dumps(data, sort_keys=True)


def reading_copy(state):
    db_path = state.resolve() / "review.sqlite3"
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        marked=dict(db.execute("SELECT id,evidence FROM reviewed")) if "reviewed" in tables else {}
        items=[dict(json.loads(body),done=key in marked and _core_evidence(marked[key])==_core_evidence(body)) for key,body in db.execute("SELECT id,finding FROM findings")]
        report_row = db.execute("SELECT body FROM report").fetchone() if "report" in tables else None
        report = json.loads(report_row[0]) if report_row else {}
    lines = ["# MarginMolt review", ""]
    for item in sorted(items, key=lambda it: (it["path"], it["line"], it["doi"])):
        label = item["label"]
        action = "Historical mention" if label == "historical" else f"[ ] Review ({label})"
        if item.get("done"): action="[x] "+action.removeprefix("[ ] ")
        if item.get("unverified"):
            action += " (previous evidence, verification pending)"
        if item.get("sourceUrl"):
            from .operator import _clean_md
            lines.extend([f'{action} | {_clean_md(item["path"])}:{item["line"]}',_clean_md(item["quote"]),item["risk"]+" · "+_clean_md(item["reason"]),item["sourceUrl"],""])
            continue
        lines.extend([f'{action} | {item["path"]}:{item["line"]}', item["quote"],
                      f'Paper: https://doi.org/{item["doi"]}',
                      f'Editorial notice: https://doi.org/{item["notice"]}'])
        details = [x for x in (item.get("noticeTitle"), item.get("retractionDate"), item.get("retractionReason")) if x]
        if details:
            lines.append(" · ".join(details))
        if item.get("risk"):
            lines.append(f'{item["risk"]} · {item.get("riskExplanation","")}')
        for r in item.get("replacements",[]):
            lines.append(f'Candidate: {r["title"]} — https://doi.org/{r["doi"]}')
        lines.append("")
    for chain in report.get("chains",[]):
        lines.append(f'{chain["path"]}:{chain["line"]} | {chain["parent"]} → {chain["doi"]} | {chain["verdict"]}')
        lines.extend(c["quote"] for c in chain["contexts"])
    return "\n".join(lines)
