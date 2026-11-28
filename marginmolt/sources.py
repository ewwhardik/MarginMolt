"""Read paragraph text and verify exact Crossref retraction relations."""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import bibtexparser
from .research import KINDS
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
    mixed: bool = False
    context: str = ""


def notebook_files(folder, pattern):
    for path in sorted(folder.rglob(pattern)):
        relative = path.relative_to(folder)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if not path.is_symlink() and path.resolve() == folder / relative and path.is_file():
            yield path


def passages(folder):
    total = 0
    keys = {}

    def read(path):
        nonlocal total
        size = path.stat().st_size
        total += size
        if size > 1_000_000 or total > 10_000_000:
            raise ValueError("Notebook exceeds the scan limit")
        return path.read_text(encoding="utf-8-sig")

    for path in notebook_files(folder, "*.bib"):
        for entry in bibtexparser.loads(read(path)).entries:
            match = DOI.search(entry.get("doi", "")) or DOI.search(entry.get("url", ""))
            doi = identifier(match[0]) if match else ""
            if DOI.fullmatch(doi):
                key = entry["ID"].casefold()
                if key in keys and keys[key] != doi:
                    raise ValueError(f"Conflicting BibTeX identifiers for {key}")
                keys[key] = doi
    for path in notebook_files(folder, "*.md"):
        relative = path.relative_to(folder)
        lines = read(path).splitlines()
        aliases = {"@" + k: v for k, v in keys.items()}
        code_lines = set()
        for token in parser.parse("\n".join(lines)):
            if token.type in ("code_block", "fence"):
                code_lines.update(range(*token.map))
        for i, line in enumerate(lines):
            definition = re.match(r"^ {0,3}\[([@^]?[\w.:-]+)\]:\s+(.*)$", line)
            if i in code_lines or not definition:
                continue
            ids = set(map(identifier, DOI.findall(definition[2])))
            if not ids:
                continue
            key = definition[1].lower()
            if len(ids) != 1 or (key in aliases and aliases[key] not in ids):
                raise ValueError(f"Ambiguous citation definition on line {i+1}")
            aliases[key] = ids.pop()
            lines[i] = ""
        tokens = parser.parse("\n".join(lines))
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
                    link = urlsplit(href)
                    if link.scheme in ("http", "https"):
                        path_str = unquote(link.path)
                        for match in DOI.findall(path_str):
                            parts.append(" "+identifier(match)+" ")
                            ids.add(identifier(match))
                        if (link.hostname or "").lower() in ("arxiv.org", "www.arxiv.org"):
                            for ax in re.findall(r"(?:^|/)(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$", path_str, re.I):
                                parts.append(" arxiv:"+ax+" ")
                                ids.add("arxiv:"+ax)
                        if (link.hostname or "").lower() in ("pubmed.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov"):
                            for pm in re.findall(r"(?:^|/)(?:pubmed/)?(\d{4,9})(?:/|$)", path_str):
                                parts.append(" PMID:"+pm+" ")
                                ids.add("pmid:"+pm)
            text = "".join(parts)
            contexts = {}
            for segment in re.split(r"(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bDr\.)(?<!\bpp\.)(?<!\bp\.)(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", text):
                targets = set(map(identifier, DOI.findall(segment)))
                targets.update("pmid:"+pm for pair in re.findall(r"\bPMID:\s*(\d{1,9})\b|pubmed\.ncbi\.nlm\.nih\.gov/(\d{4,9})",segment,re.I) for pm in pair if pm)
                targets.update("arxiv:"+n for n in re.findall(r"(?:\barxiv:\s*|arxiv\.org/abs/)(\d{4}\.\d{4,5})(?:v\d+)?\b",segment,re.I))
                targets={re.sub(r"(?:v\d+)?(?:\.(?:full|abstract|pdf))+$|v\d+$","",i,flags=re.I) if i.startswith("10.1101/") else i for i in targets}
                for wiki, bracket in re.findall(r"\[\[([^\]]+)\]\]|\[([^\]]+)\]", segment):
                    keys_in_group = [bracket] + re.findall(r"@[\w.:-]+", bracket)
                    if wiki:
                        keys_in_group.append("@"+wiki)
                    targets.update(aliases[key.lower()] for key in keys_in_group if key.lower() in aliases)
                for doi in targets:
                    contexts.setdefault(doi, []).append(segment)
            for doi, segments in sorted(contexts.items()):
                yield Passage(relative.as_posix(), token.map[0]+1, text, doi, len(contexts)>1, " ".join(segments))



class EvidenceError(ValueError):
    """An individual source could not be verified."""


class Crossref:
    def __init__(self, snapshot=None):
        self.records = json.loads(Path(snapshot).read_text(encoding="utf-8")) if snapshot else None
        self.cache = {}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "MarginMolt/0.1 (https://github.com/ewwhardik/MarginMolt)"
        self.session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=0.3,
            status_forcelist=(429, 502, 503, 504), respect_retry_after_header=False)))

    def get(self, doi):
        if doi in self.cache:
            return self.cache[doi]
        if self.records is not None:
            if doi not in self.records:
                raise EvidenceError(f"DOI missing from recorded source: {doi}")
            record = self.records[doi]
        else:
            with self.session.get("https://api.crossref.org/works/" + quote(doi, safe=""), timeout=12, allow_redirects=False, stream=True) as response:
                if response.status_code == 404:
                    raise EvidenceError(f"No Crossref record for {doi}")
                response.raise_for_status()
                raw = bytearray()
                for part in response.iter_content(16384):
                    if len(raw) + len(part) > 1_600_000:
                        raise EvidenceError(f"Crossref record too large for {doi}")
                    raw.extend(part)
                payload = json.loads(raw)
                record = payload.get("message") if isinstance(payload, dict) else None
        if not isinstance(record, dict) or record.get("DOI", "").lower() != doi:
            raise EvidenceError(f"Source identifier mismatch for {doi}")
        self.cache[doi] = record
        return record

    def notices(self, doi):
        for link in self.get(doi).get("updated-by") or []:
            if not isinstance(link, dict):
                continue
            kind = link.get("type")
            if kind not in KINDS:
                continue
            notice=str(link.get("DOI","")).lower()
            if not DOI.fullmatch(notice):
                raise EvidenceError("Malformed editorial notice identifier")
            reverse=self.get(notice).get("update-to") or []
            if not any(isinstance(r, dict) and r.get("type")==kind and r.get("DOI","").lower()==doi for r in reverse):
                raise EvidenceError(f"Unconfirmed notice relation: {notice} -> {doi}")
            yield notice
