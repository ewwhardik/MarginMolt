"""Researcher-role simulation and live, unattended watch acceptance check."""
import json
import time
from pathlib import Path
import requests
from evaluate_hosted import ROOT, URL, run

def post(session, route, **body):
    r=session.post(URL+"/api/"+route,json=body,timeout=15)
    r.raise_for_status()
    return r.json()

with requests.Session() as s:
    s.headers["Origin"]=URL
    seed=s.get(URL+"/api/state",timeout=15).json()["text"]
    started=time.monotonic()
    first=run(s,seed,depth="deep")
    seconds=round(time.monotonic()-started,2)
    claim=next(f for f in first["findings"] if f["label"]=="dependent")
    post(s,"review",id=claim["id"],done=True)
    moved=run(s,"# Lab meeting\n\n"+seed)
    assert any(f["id"]==claim["id"] and f["done"] for f in moved["findings"])
    partial=run(s,moved["text"]+"\n\nUnverified draft citation 10.5555/mm-missing-source-2026")
    assert len(partial["report"]["unresolved"])==1 and len(partial["findings"])==3
    enabled=post(s,"watch",enabled=True)
    cookie=s.cookies.copy()

# No open browser, socket, or polling until after the first alarm.
time.sleep(max(1,(enabled["nextAt"]/1000-time.time())+8))
with requests.Session() as s:
    s.headers["Origin"]=URL
    s.cookies.update(cookie)
    latest=s.get(URL+"/api/state",timeout=15).json()
    try:
        assert latest["status"]=="complete" and latest["report"]["trigger"]=="timer", latest["stage"]
        assert latest["report"]["added"]==0 and latest["report"]["reviewed"]==1
        evidence={"role":"AI acting as researcher; illustrative deep-trace walkthrough","first_scan_seconds":seconds,
                  "reviewed_claim":claim["quote"],"replacements_found":len(claim.get("replacements") or []),
                  "safe_patch_preview":claim.get("safePatch",{}).get("diff",""),
                  "moved_review_preserved":True,
                  "operator_report":partial["report"],"scheduled_report":latest["report"],
                  "scheduled_events":[e for e in latest["events"] if e["run"]==latest["run"]]}
        (ROOT/"traces/judge-walkthrough.json").write_text(json.dumps(evidence,indent=2)+"\n")
    finally:
        post(s,"watch",enabled=False)
