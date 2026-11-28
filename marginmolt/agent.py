import json
import re
import sqlite3
import time
from contextlib import closing
from uuid import uuid4

from filelock import FileLock

from .model import Reader
from .sources import Crossref, EvidenceError, passages


def stop_check(state):
    if (state / "STOP").exists():
        raise InterruptedError("STOP present")


def trace(state, run, event, **fields):
    record = dict(time=time.time(), run=run, event=event, **fields)
    line = json.dumps(record, ensure_ascii=True)
    with (state / "trace.jsonl").open("a", encoding="utf-8") as log:
        log.write(line + "\n")
    print(line, flush=True)


def scan(folder, state, snapshot=None, reader_factory=Reader):
    folder, state = folder.resolve(), state.resolve()
    if not folder.is_dir() or state == folder or folder in state.parents:
        raise ValueError("Choose a notebook directory and a separate state directory outside it")
    state.mkdir(parents=True, exist_ok=True)
    with FileLock(state / "run.lock", timeout=0):
        run = uuid4().hex
        trace(state, run, "started", source="snapshot" if snapshot else "crossref",
              reader=getattr(reader_factory, "__name__", "custom"))
        try:
            stop_check(state)
            return _scan(folder, state, snapshot, reader_factory, run)
        except Exception as err:
            trace(state, run, "stopped", reason=str(err))
            raise


def _scan(folder, state, snapshot, reader_factory, run):
    source = Crossref(snapshot)
    findings = {}
    reader = None
    decisions = {}
    unresolved = set()
    try:
        for p in passages(folder):
            stop_check(state)
            if p.doi not in decisions:
                if len(decisions) >= 100:
                    raise ValueError("One notebook run supports up to 100 distinct DOIs")
                try:
                    decisions[p.doi] = list(source.notices(p.doi))
                except EvidenceError as err:
                    decisions[p.doi] = []
                    unresolved.add(p.doi)
                    trace(state, run, "unresolved", doi=p.doi, reason=str(err))
                    continue
                trace(state, run, "checked_doi", doi=p.doi, notices=decisions[p.doi])
            for notice in decisions[p.doi]:
                if reader is None:
                    reader = reader_factory()
                label, scores = ("ambiguous", {}) if p.mixed else reader.assess(p.text)
                if label == "historical" and re.search(r"\b(?:we (?:use[d]?|rely|assume)|relies on|based on|supports? our|classif(?:y|ication)|output|respond|ignore)\b", p.text, re.I):
                    label = "ambiguous"
                if label == "historical" and not re.search(r"\b(?:retract(?:ed|ions?)|withdrawn|withdrew|withdrawal)\b", p.text, re.I):
                    label = "ambiguous"
                key = json.dumps([p.path, p.line, p.doi, notice])
                findings[key] = json.dumps(dict(path=p.path, line=p.line, doi=p.doi, notice=notice,
                                                  quote=p.text, label=label, scores=scores), sort_keys=True)
                trace(state, run, "assessed", path=p.path, line=p.line, label=label, scores=scores)
    finally:
        source.session.close()
    with closing(sqlite3.connect(state / "review.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS notebook (path TEXT PRIMARY KEY)")
        previous = db.execute("SELECT path FROM notebook").fetchone()
        if previous and previous[0] != str(folder):
            raise ValueError("State belongs to another notebook")
        db.execute("INSERT OR IGNORE INTO notebook VALUES (?)", (str(folder),))
        db.execute("CREATE TABLE IF NOT EXISTS findings (id TEXT PRIMARY KEY, finding TEXT)")
        old = dict(db.execute("SELECT id, finding FROM findings"))
        for key, value in old.items():
            prior = json.loads(value)
            doi = prior["doi"]
            if doi in decisions and prior["notice"] not in decisions[doi]:
                if doi not in unresolved:
                    trace(state, run, "unresolved", doi=doi, reason="Previously verified notice missing")
                unresolved.add(doi)
        findings = {key: value for key, value in findings.items() if json.loads(value)["doi"] not in unresolved}
        for key, value in old.items():
            prior = json.loads(value)
            if prior["doi"] in unresolved:
                prior["unverified"] = True
                findings[key] = json.dumps(prior, sort_keys=True)
        changes = [(key, val) for key, val in findings.items() if old.get(key) != val]
        retired = old.keys() - findings.keys()
        stop_check(state)
        db.executemany("INSERT OR REPLACE INTO findings VALUES (?,?)", changes)
        db.executemany("DELETE FROM findings WHERE id=?", [(key,) for key in retired])
        stop_check(state)
    result = dict(unresolved=sorted(unresolved), updated=len(changes), retired=len(retired), tasks=sum(
        json.loads(v)["label"] != "historical" for v in findings.values()))
    trace(state, run, "committed", **result)
    return result


def reading_copy(state):
    db_path = state.resolve() / "review.sqlite3"
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        items = [json.loads(row[0]) for row in db.execute("SELECT finding FROM findings")]
    lines = ["# MarginMolt review", ""]
    for item in sorted(items, key=lambda it: (it["path"], it["line"], it["doi"])):
        label = item["label"]
        action = "Historical mention" if label == "historical" else f"[ ] Review ({label})"
        if item.get("unverified"):
            action += " (previous evidence, verification pending)"
        lines.extend([f'{action} | {item["path"]}:{item["line"]}', item["quote"],
                      f'Paper: https://doi.org/{item["doi"]}',
                      f'Retraction: https://doi.org/{item["notice"]}', ""])
    return "\n".join(lines)
