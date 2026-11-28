"""Local operator actions over an existing, workspace-scoped review database."""
import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock

def _core_evidence(raw):
    data=json.loads(raw)
    data.pop("unverified",None)
    return json.dumps(data,sort_keys=True)

def _clean_md(text):
    return " ".join(str(text or "").splitlines()).strip().lstrip(">").strip()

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
                      "> Paper: https://doi.org/"+f["doi"]+" | Notice: https://doi.org/"+f["notice"]])
        for r in f.get("replacements",[]):
            lines.append("> Candidate replacement: "+_clean_md(r.get("title",""))+" (https://doi.org/"+r["doi"]+")")
        lines.append("")
    if (state/"STOP").exists():raise InterruptedError("STOP present")
    with path.open("x",encoding="utf-8") as out:out.write("\n".join(lines))
    return path
