"""Read paragraph text and verify exact Crossref retraction relations."""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import requests
from markdown_it import MarkdownIt
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.I)
parser = MarkdownIt("commonmark")


def identifier(value):
    value = value.lower().rstrip(".,;:")
    while value.endswith(")") and value.count(")") > value.count("("):
        value = value[:-1]
    return value


@dataclass(frozen=True)
class Passage:
    path: str
    line: int
    text: str
    doi: str


def passages(folder):
    total = 0
    for path in sorted(folder.rglob("*.md")):
        relative = path.relative_to(folder)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if path.is_symlink() or path.resolve() != folder / relative:
            continue
        size = path.stat().st_size
        total += size
        if size > 1_000_000 or total > 10_000_000:
            raise ValueError("Notebook exceeds the scan limit")
        tokens = parser.parse(path.read_text(encoding="utf-8-sig"))
        for i, token in enumerate(tokens):
            if token.type != "inline" or tokens[i - 1].type != "paragraph_open":
                continue
            parts, ids = [], set()
            for child in token.children or []:
                if child.type in {"text", "softbreak", "hardbreak"}:
                    parts.append(child.content or " ")
                    ids.update(map(identifier, DOI.findall(child.content)))
                if child.type == "link_open":
                    href = child.attrGet("href") or ""
                    match = re.fullmatch(r"https?://(?:dx\.)?doi\.org/(" + DOI.pattern + ")", href, re.I)
                    if match:
                        ids.add(identifier(match[1]))
            for doi in sorted(ids):
                yield Passage(relative.as_posix(), token.map[0] + 1, "".join(parts), doi)


class Crossref:
    def __init__(self, snapshot=None):
        self.records = json.loads(Path(snapshot).read_text(encoding="utf-8")) if snapshot else None
        self.cache = {}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "MarginMolt/0.1 (https://github.com/adimataprabhata/MarginMolt)"
        self.session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=0.3,
            status_forcelist=(429, 502, 503, 504), respect_retry_after_header=False)))

    def get(self, doi):
        if doi in self.cache:
            return self.cache[doi]
        if self.records is not None:
            if doi not in self.records:
                raise ValueError(f"DOI missing from recorded source: {doi}")
            record = self.records[doi]
        else:
            response = self.session.get("https://api.crossref.org/works/" + quote(doi, safe=""), timeout=12)
            if response.status_code == 404:
                raise ValueError(f"No Crossref record for {doi}")
            response.raise_for_status()
            record = response.json()["message"]
        if record.get("DOI", "").lower() != doi:
            raise ValueError(f"Source identifier mismatch for {doi}")
        self.cache[doi] = record
        return record

    def notices(self, doi):
        def relations(record, key):
            return {r["DOI"].lower() for r in record.get(key, [])
                    if r.get("type") == "retraction" and DOI.fullmatch(r.get("DOI", ""))}
        for notice in sorted(relations(self.get(doi), "updated-by")):
            if doi not in relations(self.get(notice), "update-to"):
                raise ValueError(f"Unconfirmed notice relation: {notice} -> {doi}")
            yield notice
