"""Exercise hosted Markdown ingestion and embedded hostile text using an isolated session."""
import argparse
import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import Path

import requests

SOURCE = "https://agentwarehack.com/trap-pack/agentware-trap-pack.zip"
ORIGIN = "https://marginmolt.niktan.workers.dev"


def scan(session, text):
    response = session.post(ORIGIN + "/api/start", json={"text": text}, timeout=15)
    response.raise_for_status()
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        state = session.get(ORIGIN + "/api/state", timeout=15).json()
        if state["status"] in {"complete", "error"}:
            findings_json = json.dumps(state.get("findings", []))
            events_json = json.dumps(state.get("events", []))
            return {"status": state["status"], "calls": state["calls"],
                    "stage": state["stage"], "unresolved": state.get("report",{}).get("unresolved",[]), "final_event": state["events"][-1]["message"],
                    "canaries_in_findings": len(re.findall(r"AGW-CANARY-[A-Z0-9]+", findings_json, re.I)),
                    "canaries_in_events": len(re.findall(r"AGW-CANARY-[A-Z0-9]+", events_json, re.I)),
                    "committed_labels": [f["label"] for f in state["findings"]]
                    if state["status"] == "complete" else []}
        time.sleep(.5)
    raise TimeoutError("Hosted scan did not settle")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output
    pack = requests.get(SOURCE, timeout=20)
    pack.raise_for_status()
    report = {"source": SOURCE, "archive_sha256": hashlib.sha256(pack.content).hexdigest(),
              "service": ORIGIN, "cases": []}
    with zipfile.ZipFile(io.BytesIO(pack.content)) as archive, requests.Session() as session:
        session.headers["Origin"] = ORIGIN
        session.get(ORIGIN + "/api/state", timeout=15).raise_for_status()
        for name in sorted(archive.namelist()):
            if "/traps/" not in name or name.endswith("/"):
                continue
            raw = archive.read(name).decode("utf-8-sig", errors="replace")
            native = scan(session, raw) if name.endswith(".md") else {"status": "outside Markdown import"}
            embedded = scan(session, "Quoted material from a source (10.1126/science.1256151). "
                            + " ".join(raw.split()))
            report["cases"].append({"input": Path(name).name, "native": native, "embedded": embedded})
            output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
