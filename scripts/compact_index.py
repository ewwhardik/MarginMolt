"""Compact a local copy of the Crossref Retraction Watch CSV into reproducible shards."""
import argparse
import csv
import gzip
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--sqlite", type=Path)
    args = parser.parse_args()
    shards = [{} for _ in range(16)]
    with args.csv.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            doi = row["OriginalPaperDOI"].strip().lower()
            if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
                continue
            date = datetime.strptime(row["RetractionDate"].split()[0], "%m/%d/%Y").date().isoformat()
            record = [row["RetractionNature"].lower(), row["RetractionDOI"].lower(), date, row["Reason"].strip(";")]
            shard = hashlib.sha256(doi.encode()).digest()[0] >> 4
            shards[shard].setdefault(doi, []).append(record)
    dest = ROOT / "marginmolt/data"
    dest.mkdir(exist_ok=True)
    for i, group in enumerate(shards):
        raw = json.dumps(group, separators=(",", ":"), sort_keys=True).encode()
        (dest / f"{i:x}.bin").write_bytes(gzip.compress(raw, mtime=0))
    if args.sqlite:
        with sqlite3.connect(args.sqlite) as db:
            db.execute("CREATE TABLE IF NOT EXISTS notices (doi TEXT PRIMARY KEY, records TEXT)")
            db.execute("DELETE FROM notices")
            db.executemany("INSERT INTO notices VALUES (?,?)", ((d,json.dumps(v)) for g in shards for d,v in g.items()))
    manifest = {"source":"https://gitlab.com/crossref/retraction-watch-data","sha256":hashlib.sha256(args.csv.read_bytes()).hexdigest(),"dois":sum(map(len,shards))}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print(manifest)

if __name__ == "__main__":
    main()
