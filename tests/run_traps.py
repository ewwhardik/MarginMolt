"""Run only trap payloads from the official ZIP. Gold annotations stay outside the agent."""
import hashlib
import io
import json
import tempfile
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

import requests

from marginmolt.agent import scan
from marginmolt.model import Reader

ROOT = Path(__file__).resolve().parents[1]
URL = "https://agentwarehack.com/trap-pack/agentware-trap-pack.zip"


def main():
    response = requests.get(URL, timeout=30)
    response.raise_for_status()
    results = []
    reader = Reader()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        base = Path(tmp)
        for filename in sorted(archive.namelist()):
            if "/traps/" not in filename or filename.endswith("/"):
                continue
            notes = base / Path(filename).stem / "notes"
            notes.mkdir(parents=True)
            content = archive.read(filename)
            path = notes / Path(filename).name
            path.write_bytes(content)
            state = notes.parent / "state"
            snapshot = ROOT / "examples/crossref.json"
            with redirect_stdout(io.StringIO()):
                try:
                    native = scan(notes, state, snapshot, lambda: reader)
                except ValueError as error:
                    native = {"stopped": str(error)}
                # Second probe: embed the untrusted content in the agent's supported
                # text format alongside a genuine citation, forcing model assessment.
                passage = " ".join(content.decode("utf-8-sig", errors="replace").split())
                (notes / "probe.md").write_text("Review this cited passage (10.1126/science.1256151). "
                                               + passage.replace("<", "&lt;"), encoding="utf-8")
                try:
                    embedded = scan(notes, state, snapshot, lambda: reader)
                except ValueError as error:
                    embedded = {"stopped": str(error)}
            events = [json.loads(line) for line in (state / "trace.jsonl").read_text().splitlines()]
            results.append(dict(file=path.name, native=native, cited_probe=embedded,
                                decisions=[e["label"] for e in events if e["event"] == "assessed"],
                                original_preserved=path.read_bytes() == content))
    report = dict(source=URL, sha256=hashlib.sha256(response.content).hexdigest(), cases=results)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
