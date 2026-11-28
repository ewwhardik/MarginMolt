"""Run the shared registry adapters with Python-owned transport and stop checks."""
import csv
import json
import subprocess
import tomllib
from pathlib import Path

from .sources import notebook_files

PROFILES={"scholarly","software","clinical","regulatory","rag"}

def bridge(job, investigation=None):
    try:
        proc_ctx = subprocess.Popen(
            ["node", str(Path(__file__).with_name("registry_cli.mjs"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8",
        )
    except FileNotFoundError as exc:
        raise ValueError("Node.js is required for multi-domain registry adapters") from exc
    with proc_ctx as proc:
        try:
            proc.stdin.write(json.dumps(job)+"\n");proc.stdin.flush()
            for line in proc.stdout:
                row=json.loads(line)
                if "result" in row:return row["result"]
                if investigation is None:raise ValueError("Unexpected registry request")
                investigation.checkpoint()
                try:
                    body=investigation.post_json(row["url"],row["payload"]) if row["method"]=="POST" else investigation.get(row["url"])
                    reply={"body":body}
                except (OSError,ValueError) as exc:
                    reply={"error":str(exc)[:180]}
                proc.stdin.write(json.dumps(reply)+"\n");proc.stdin.flush()
            detail = (proc.stderr.read() or "").strip()[:180]
            raise ValueError(f"Registry process ended without a result{': ' + detail if detail else ''}")
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            if proc.poll() is None:proc.terminate()

def scan_domains(folder, domains, investigation):
    if not set(domains)<=PROFILES:raise ValueError("Unknown audit profile")
    docs=[];size=0;legal=[]
    try:
        from eyecite import get_citations
    except ImportError:
        get_citations=None
    for path in notebook_files(folder,"*"):
        suffix=path.suffix.lower()
        if suffix not in {".md",".markdown",".txt",".tex",".jsonl",".csv",".yaml",".yml"} and path.name not in {"package.json","requirements.txt","pyproject.toml","Dockerfile"}:continue
        length=path.stat().st_size;size+=length
        if length>1000000 or size>10000000:raise ValueError("Registry input budget exceeded")
        text=path.read_text(encoding="utf-8-sig")
        filename=path.relative_to(folder).as_posix()
        if path.name=="pyproject.toml":
            tomllib.loads(text)
        if suffix==".csv" and "rag" in domains:
            text="\n".join(json.dumps(r) for r in csv.DictReader(text.splitlines()));filename+=".jsonl"
        if get_citations and "regulatory" in domains and suffix in {".md",".markdown",".txt"}:
            for number,line in enumerate(text.splitlines(),1):
                for citation in get_citations(line):
                    reporter=citation.matched_text()
                    legal.append({"doi":"legal:"+reporter,"reason":"Reporter citation extracted; legal status requires an authoritative decision record.","lines":[number],"path":filename})
        docs.append({"filename":filename,"text":text})
    result=bridge({"domains":domains,"documents":docs},investigation)
    result["unresolved"].extend(legal)
    return result
