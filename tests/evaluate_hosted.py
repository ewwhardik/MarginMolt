"""Run the fixed author-labelled challenge set through the public production entry point."""
import json
import sys
import time
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
URL = "https://marginmolt.niktan.workers.dev"
DOI = "10.1126/science.1256151"

def run(session, text, depth="direct"):
    response = session.post(URL + "/api/start", json={"text": text, "depth": depth}, timeout=20)
    response.raise_for_status()
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        state = session.get(URL + "/api/state", timeout=20).json()
        if state["status"] == "complete":
            return state
        if state["status"] in ("stopped","error"):
            raise RuntimeError(state["stage"])
        time.sleep(.45)
    raise TimeoutError("scan")

if __name__ == "__main__":
    cases = json.loads((ROOT / "tests/intent-cases.json").read_text())
    results = []
    with requests.Session() as session:
        session.headers["Origin"] = URL
        session.get(URL + "/api/state", timeout=20).raise_for_status()
        for offset in range(0,len(cases),8):
            group = cases[offset:offset+8]
            state = run(session,"\n\n".join(q+" "+DOI for _,q in group))
            for label,q in group:
                row = next(f for f in state["findings"] if f["quote"] == q+" "+DOI)
                results.append(dict(passage=q,expected=label,predicted=row["label"]))
    output = ROOT / "traces" / sys.argv[1]
    output.write_text(json.dumps(results,indent=2)+"\n")
    print(sum(r["expected"]==r["predicted"] for r in results),"/",len(results))
