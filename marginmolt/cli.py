import argparse
from contextlib import redirect_stdout
from .domains import bridge
import json
from .operator import audit, mark, sidecars, enforce_stop, generate_patch, deliver_webhook, status_summary
from .research import Investigation, build_atom_feed
from .sources import Crossref
from .mcp import serve
import os
from tempfile import NamedTemporaryFile
import sys
import time
from pathlib import Path

from .agent import reading_copy, scan, stop_check
from .cloud import CloudReader
from .model import Reader, model_files


def main():
    parser = argparse.ArgumentParser(description="Trace retractions to the passages that cite them.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="Download and verify the local model")
    for name in ("scan", "watch", "review"):
        sub = commands.add_parser(name)
        sub.add_argument("--state", type=Path, default=Path(".marginmolt"))
        if name != "review":
            sub.add_argument("--domains",default="scholarly",help="Comma-separated audit domains")
            sub.add_argument("--format",choices=["text","json","openvex","quarantine","sarif"],default="text")
            sub.add_argument("--out",type=Path)
            sub.add_argument("--deep",action="store_true",help="Inspect bibliography citation chains")
            sub.add_argument("notebook", type=Path, nargs="?")
            sub.add_argument("--zotero", type=Path, help="Read-only path to zotero.sqlite library")
            sub.add_argument("--resolve-prose", action="store_true", help="Resolve unambiguous Author-Year citations")
            sub.add_argument("--webhook", help="HTTPS Slack, Discord, or JSON webhook for open findings")
            sub.add_argument("--model", choices=("local", "cloudflare"), default="local")
            sub.add_argument("--snapshot", type=Path, help="Use recorded Crossref evidence")
        if name == "watch":
            sub.add_argument("--interval", type=int, default=3600)
            sub.add_argument("--emit-sidecars",type=Path,metavar="DIR")
            sub.add_argument("--topic", help="Monitor retracted literature matching a topic or ORCID")
            sub.add_argument("--atom", type=Path, help="Write RFC 4287 Atom feed XML for --topic alerts")
    for name in ("stop","reset","mark","export","mcp","patch","status"):
        sub=commands.add_parser(name)
        sub.add_argument("--state",type=Path,default=Path(".marginmolt"))
        if name=="mark":
            sub.add_argument("id")
            sub.add_argument("--reopen",action="store_true")
        if name=="mcp":
            sub.add_argument("notebook",type=Path)
            sub.add_argument("--snapshot",type=Path)
        if name=="patch":
            sub.add_argument("--out",type=Path,help="Write unified diff cleanly using exclusive creation")
            sub.add_argument("--finding",help="Limit patch to one finding ID")
    args = parser.parse_args()
    try:
        if args.command in {"scan","watch","mcp"}:
            enforce_stop(args.state)
        if args.command=="stop":
            args.state.mkdir(parents=True,exist_ok=True)
            with (args.state/"STOP").open("ab"):pass
            print("Stop latched")
            return 0
        if args.command=="reset":
            (args.state/"STOP").unlink(missing_ok=True)
            print("Workspace re-armed")
            return 0
        if args.command=="mark":
            mark(args.state,args.id,not args.reopen)
            return 0
        if args.command=="export":
            print(json.dumps(audit(args.state),indent=2))
            return 0
        if args.command=="mcp":
            serve(args)
            return 0
        if args.command=="patch":
            diff_text, bib_text = generate_patch(args.state, args.finding)
            combined = diff_text + (("\n\n# Suggested BibTeX additions\n" + bib_text) if bib_text else "")
            if args.out:
                with args.out.open("x", encoding="utf-8") as handle:
                    handle.write(combined + ("\n" if combined else ""))
                print(str(args.out))
            else:
                print(combined or "# No open dependent or ambiguous passages require patching.")
            return 0
        if args.command=="status":
            print(status_summary(args.state))
            return 0
        if args.command == "prepare":
            print(model_files())
        elif args.command == "review":
            print(reading_copy(args.state))
        elif args.command in ("scan", "watch"):
            if args.command == "watch" and args.topic and not args.notebook and not args.zotero:
                src = Crossref(args.snapshot)
                try:
                    inv = Investigation(src, lambda: stop_check(args.state))
                    args.state.mkdir(parents=True, exist_ok=True)
                    hits = inv.topic_watch(args.topic)
                    if args.atom:
                        args.atom.write_text(build_atom_feed(args.topic, hits), encoding="utf-8")
                    print(json.dumps({"topic": args.topic, "count": len(hits), "items": hits}, indent=2))
                finally:
                    src.session.close()
                return 0
            if not args.notebook and not args.zotero:
                parser.error("Provide a notebook directory or --zotero <path-to-zotero.sqlite>")
            reader_cls = CloudReader if args.model == "cloudflare" else Reader
            if args.command == "scan":
                with redirect_stdout(sys.stderr):
                    result = scan(args.notebook, args.state, args.snapshot, reader_cls, deep=args.deep, resolve_prose=args.resolve_prose, zotero=args.zotero,domains=args.domains.split(","))
                ws=audit(args.state)["workspace"]
                if args.format in ("openvex","quarantine","sarif"):
                    ws["report"]["unresolved"]=ws["report"].get("registryUnresolved",[])
                    artifact = bridge({"format": args.format, "workspace": ws})
                    if artifact is None:
                        raise ValueError("No package advisory statements available for OpenVEX export.")
                    output = json.dumps(artifact, indent=2)
                elif args.format=="json":output=json.dumps(ws,indent=2)
                else:output=reading_copy(args.state)
                if args.out:
                    with args.out.open("x",encoding="utf-8") as stream:stream.write(output+"\n")
                else:print(output)
                if args.webhook and result.get("tasks"):
                    deliver_webhook(args.webhook, audit(args.state)["workspace"])
            else:
                if args.interval < 10:
                    parser.error("Minimum interval is 10 seconds")
                while True:
                    result = scan(args.notebook, args.state, args.snapshot, reader_cls, deep=args.deep, resolve_prose=args.resolve_prose, zotero=args.zotero,domains=args.domains.split(","))
                    if args.webhook and result.get("tasks"):
                        deliver_webhook(args.webhook, audit(args.state)["workspace"])
                    if args.topic:
                        src = Crossref(args.snapshot)
                        try:
                            hits = Investigation(src, lambda: stop_check(args.state)).topic_watch(args.topic)
                            if args.atom:
                                args.atom.write_text(build_atom_feed(args.topic, hits), encoding="utf-8")
                        finally:
                            src.session.close()
                    brief = reading_copy(args.state)
                    if result["unresolved"]:
                        brief += "\nUnresolved sources: " + ", ".join(result["unresolved"]) + "\n"
                    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.state, delete=False) as draft:
                        draft.write(brief)
                    try:
                        stop_check(args.state)
                        os.replace(draft.name, args.state / "review-brief.md")
                    finally:
                        Path(draft.name).unlink(missing_ok=True)
                    if args.emit_sidecars and args.notebook:
                        sidecars(args.state,args.notebook,args.emit_sidecars)
                    for _ in range(args.interval):
                        stop_check(args.state)
                        time.sleep(1)
    except KeyboardInterrupt:
        return 130
    except Exception as err:
        print(f"MarginMolt stopped: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
