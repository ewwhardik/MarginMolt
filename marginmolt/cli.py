import argparse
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
            sub.add_argument("notebook", type=Path)
            sub.add_argument("--model", choices=("local", "cloudflare"), default="local")
            sub.add_argument("--snapshot", type=Path, help="Use recorded Crossref evidence")
        if name == "watch":
            sub.add_argument("--interval", type=int, default=3600)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            print(model_files())
        elif args.command == "review":
            print(reading_copy(args.state))
        elif args.command == "scan":
            scan(args.notebook, args.state, args.snapshot, CloudReader if args.model == "cloudflare" else Reader)
        else:
            if args.interval < 10:
                parser.error("Minimum interval is 10 seconds")
            while True:
                result = scan(args.notebook, args.state, args.snapshot, CloudReader if args.model == "cloudflare" else Reader)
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
