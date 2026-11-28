"""Read paragraph text and verify exact Crossref retraction relations."""
import json
import re
import shutil
import sqlite3
import zlib
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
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
    inferred_from: str = ""
    domain: str = "scholarly"
    chunkMeta: dict | None = None

    @property
    def targetId(self):
        return self.doi

    @property
    def kind(self):
        return self.doi.partition(":")[0] if ":" in self.doi else "doi"


def notebook_files(folder, pattern):
    for path in sorted(folder.rglob(pattern)):
        relative = path.relative_to(folder)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if not path.is_symlink() and path.resolve() == folder / relative and path.is_file():
            yield path


_PROSE_CITE_RE = re.compile(
    r"(?:\(([A-Z][a-zA-Z'\-]{1,24})(?:\s*(?:&|and)\s*([A-Z][a-zA-Z'\-]{1,24})|\s+et\s+al\.?)?,?\s+((?:19|20)\d{2})\))"
    r"|(?:\b([A-Z][a-zA-Z'\-]{1,24})(?:\s*(?:&|and)\s*([A-Z][a-zA-Z'\-]{1,24})|\s+et\s+al\.?)?\s+\(((?:19|20)\d{2})\))"
)


def extract_prose_refs(segment):
    """Find strict academic Author-Year mentions inside prose without guessing bare years."""
    out = []
    seen = set()
    for m in _PROSE_CITE_RE.finditer(segment):
        raw = m.group(0)
        a1 = m.group(1) or m.group(4)
        a2 = m.group(2) or m.group(5)
        yr = m.group(3) or m.group(6)
        if not a1 or not yr:
            continue
        if a1.lower() in {"fig", "figure", "table", "section", "chapter", "equation", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "see", "since", "circa"}:
            continue
        key = (raw, a1.lower(), (a2 or "").lower(), int(yr))
        if key not in seen:
            seen.add(key)
            out.append((raw, a1, a2, int(yr)))
    return out


def _decode_pdf_literal(raw):
    out = []
    i = 0
    n = len(raw)
    escapes = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "(": "(", ")": ")", "\\": "\\"}
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt in "01234567":
                oct_digits = nxt
                j = i + 2
                while j < n and len(oct_digits) < 3 and raw[j] in "01234567":
                    oct_digits += raw[j]
                    j += 1
                out.append(chr(int(oct_digits, 8)))
                i = j
                continue
            if nxt in "\r\n":
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_pdf_text(raw_bytes):
    """Extract readable text blocks from uncompressed or FlateDecode PDF streams."""
    if not raw_bytes.lstrip()[:8].startswith(b"%PDF"):
        raise ValueError("Invalid PDF header")
    if re.search(rb"/Encrypt\b", raw_bytes):
        raise ValueError("Encrypted PDFs are not supported; export to Markdown or unencrypted PDF.")
    chunks = []
    streams = list(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw_bytes, re.S))
    for match in streams:
        body = match.group(1)
        decoded = None
        for attempt in (body, body.rstrip(b"\r\n")):
            try:
                decoded = zlib.decompress(attempt).decode("latin-1", errors="ignore")
                break
            except zlib.error:
                pass
        if decoded is None and b"BT" in body and (b"Tj" in body or b"TJ" in body):
            decoded = body.decode("latin-1", errors="ignore")
        if not decoded or ("Tj" not in decoded and "TJ" not in decoded):
            continue
        lines = []
        for bt in re.finditer(r"\bBT\b(.*?)\bET\b", decoded, re.S) or [None]:
            block = bt.group(1) if bt is not None else decoded
            buf = []
            # Walk tokens matching literal string / array text-show operators and line moves
            pos = 0
            while pos < len(block):
                if block[pos] == "(":
                    depth = 1
                    j = pos + 1
                    while j < len(block) and depth > 0:
                        if block[j] == "\\" and j + 1 < len(block):
                            j += 2
                            continue
                        if block[j] == "(":
                            depth += 1
                        elif block[j] == ")":
                            depth -= 1
                        j += 1
                    lit = _decode_pdf_literal(block[pos + 1 : j - 1])
                    tail = block[j : j + 16]
                    if re.match(r'\s*(?:Tj|\'|")', tail):
                        buf.append(lit)
                        if re.match(r'\s*(?:\'|")', tail):
                            buf.append("\n")
                    else:
                        buf.append(lit)
                    pos = j
                    continue
                m_move = re.match(r"[-+]?\d*\.?\d+\s+[-+]?\d*\.?\d+\s+(?:Td|TD)\b|\bT\*", block[pos : pos + 32])
                if m_move:
                    buf.append("\n")
                    pos += m_move.end()
                    continue
                pos += 1
            text_block = re.sub(r"[ \t]+", " ", "".join(buf)).strip()
            if text_block:
                lines.append(text_block)
        if lines:
            chunks.append("\n\n".join(lines))
    joined = "\n\n".join(chunks).strip()
    if len(re.sub(r"\s+", "", joined)) < 30 or not re.search(r"[A-Za-z]{3,}", joined):
        raise ValueError("PDF contains no extractable text (possibly scanned images or custom font encoding); extract text or paste DOIs.")
    return joined


def zotero_passages(db_path):
    """Read Zotero library items strictly in read-only mode and yield citation Passages."""
    db_path = Path(db_path).resolve()
    if not db_path.is_file():
        raise ValueError(f"Zotero database not found: {db_path}")

    def read_rows(conn):
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"items", "itemData", "itemDataValues", "fields"}.issubset(tables):
            raise ValueError(f"Not a valid Zotero SQLite schema: {db_path.name}")
        deleted = "AND i.itemID NOT IN (SELECT itemID FROM deletedItems)" if "deletedItems" in tables else ""
        sql = f"""
            SELECT i.itemID, i.key, f.fieldName, v.value
            FROM items i
            JOIN itemData d ON d.itemID = i.itemID
            JOIN fields f ON f.fieldID = d.fieldID
            JOIN itemDataValues v ON v.valueID = d.valueID
            WHERE f.fieldName IN ('DOI', 'url', 'title', 'abstractNote') {deleted}
            ORDER BY i.itemID
        """
        grouped = {}
        for item_id, item_key, field_name, value in conn.execute(sql):
            grouped.setdefault((item_id, item_key), {})[field_name] = str(value or "").strip()
        return grouped

    try:
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            grouped = read_rows(conn)
    except sqlite3.OperationalError:
        with TemporaryDirectory() as tmp:
            copy_path = Path(tmp) / "zotero.sqlite"
            shutil.copy2(db_path, copy_path)
            with closing(sqlite3.connect(copy_path.as_uri() + "?mode=ro", uri=True)) as conn:
                grouped = read_rows(conn)

    for (item_id, item_key), fields in grouped.items():
        doi_raw = fields.get("DOI", "")
        url_raw = fields.get("url", "")
        title = fields.get("title", "") or item_key
        abstract = fields.get("abstractNote", "")
        match = DOI.search(doi_raw) or DOI.search(url_raw)
        doi = identifier(match[0]) if match else ""
        if not DOI.fullmatch(doi):
            if "arxiv.org/" in url_raw.lower():
                m = re.search(r"(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?", url_raw, re.I)
                if m:
                    doi = "arxiv:" + m.group(1)
            elif "pubmed.ncbi.nlm.nih.gov/" in url_raw.lower():
                m = re.search(r"/(\d{4,9})(?:/|$)", url_raw)
                if m:
                    doi = "pmid:" + m.group(1)
        if not doi:
            continue
        quote_text = f"{title} — {doi}" if not abstract else f"{title}. {abstract[:600]} ({doi})"
        yield Passage(f"zotero://{item_key}", int(item_id), quote_text, doi, False, quote_text)


def _strip_tex_comments(lines):
    cleaned = []
    for line in lines:
        cleaned.append(re.sub(r"(?<!\\)%.*$", "", line))
    return cleaned


def _tex_paragraphs(lines):
    cleaned = _strip_tex_comments(lines)
    env_block = None
    para = []
    first_line = 1
    para_break = re.compile(r"^\s*\\(?:section|subsection|subsubsection|chapter|paragraph|part|item|begin|end)\b")

    def flush():
        nonlocal para
        text = " ".join(x.strip() for x in para if x.strip()).strip()
        para = []
        if text:
            return first_line, text
        return None

    for idx, line in enumerate(cleaned, start=1):
        stripped = line.strip()
        if env_block:
            if re.search(rf"\\end\{{{re.escape(env_block)}\}}", stripped):
                env_block = None
            continue
        m_env = re.match(r"\\begin\{(verbatim|lstlisting|minted|comment)\}", stripped)
        if m_env:
            emitted = flush()
            if emitted:
                yield emitted
            env_block = m_env.group(1)
            continue
        if not stripped:
            emitted = flush()
            if emitted:
                yield emitted
            continue
        if para_break.match(stripped) and para:
            emitted = flush()
            if emitted:
                yield emitted
        if not para:
            first_line = idx
        para.append(line)
    emitted = flush()
    if emitted:
        yield emitted


def _yield_text_passages(rel_path, start_line, raw_text, aliases, keys_meta, prose_resolver=None, resolve_prose=False):
    # Normalize common TeX wrappers into readable prose for sentence splitting & classification
    readable = re.sub(r"\\(?:cite[a-z*]*)\s*(?:\[[^\]]*\]){0,2}\{([^}]+)\}", lambda m: "[" + ", ".join("@" + k.strip() for k in m.group(1).split(",") if k.strip()) + "]", raw_text)
    readable = re.sub(r"\\(?:href|url)\{([^}]+)\}(?:\{[^}]*\})?", r" \1 ", readable)
    readable = re.sub(r"\\(?:textbf|textit|emph|text|mathrm)\{([^}]*)\}", r"\1", readable)
    segments = re.split(r"(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bDr\.)(?<!\bpp\.)(?<!\bp\.)(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", readable)
    contexts = {}
    inferred_map = {}
    for segment in segments:
        targets = set(map(identifier, DOI.findall(segment)))
        targets.update("pmid:" + pm for pair in re.findall(r"\bPMID:\s*(\d{1,9})\b|pubmed\.ncbi\.nlm\.nih\.gov/(\d{4,9})", segment, re.I) for pm in pair if pm)
        targets.update("arxiv:" + n for n in re.findall(r"(?:\barxiv:\s*|arxiv\.org/(?:abs|pdf)/)(\d{4}\.\d{4,5})(?:v\d+)?\b", segment, re.I))
        targets = {re.sub(r"(?:v\d+)?(?:\.(?:full|abstract|pdf))+$|v\d+$", "", i, flags=re.I) if i.startswith("10.1101/") else i for i in targets}
        for wiki, bracket in re.findall(r"\[\[([^\]]+)\]\]|\[([^\]]+)\]", segment):
            keys_in_group = [bracket] + re.findall(r"@[\w.:-]+", bracket)
            if wiki:
                keys_in_group.append("@" + wiki)
            targets.update(aliases[key.lower()] for key in keys_in_group if key.lower() in aliases)
        if resolve_prose:
            for raw, a1, a2, yr in extract_prose_refs(segment):
                bib_hits = [doi for doi, authors, byear in keys_meta if byear == yr and a1.lower() in authors and (not a2 or a2.lower() in authors)]
                if len(set(bib_hits)) == 1:
                    hit = bib_hits[0]
                    targets.add(hit)
                    inferred_map.setdefault(hit, raw)
                elif prose_resolver is not None:
                    hit_doi, _title = prose_resolver(a1, a2, yr)
                    if hit_doi:
                        targets.add(hit_doi)
                        inferred_map.setdefault(hit_doi, raw)
        for doi in targets:
            contexts.setdefault(doi, []).append(segment)
    for doi, segs in sorted(contexts.items()):
        yield Passage(rel_path, start_line, readable, doi, len(contexts) > 1, " ".join(segs), inferred_map.get(doi, ""))


def passages(folder=None, resolve_prose=False, zotero_db=None, prose_resolver=None):
    total = 0
    keys = {}
    keys_meta = []

    def read(path):
        nonlocal total
        size = path.stat().st_size
        total += size
        if size > 1_000_000 or total > 10_000_000:
            raise ValueError("Notebook exceeds the scan limit")
        return path.read_text(encoding="utf-8-sig")

    if folder is not None:
        folder = Path(folder)
        for path in notebook_files(folder, "*.bib"):
            for entry in bibtexparser.loads(read(path)).entries:
                match = DOI.search(entry.get("doi", "")) or DOI.search(entry.get("url", ""))
                doi = identifier(match[0]) if match else ""
                if DOI.fullmatch(doi):
                    key = entry["ID"].casefold()
                    if key in keys and keys[key] != doi:
                        raise ValueError(f"Conflicting BibTeX identifiers for {key}")
                    keys[key] = doi
                    yr_m = re.search(r"\b((?:19|20)\d{2})\b", str(entry.get("year", "")))
                    authors = {w.lower() for w in re.findall(r"[A-Za-z'-]{2,}", str(entry.get("author", "")))}
                    if yr_m and authors:
                        keys_meta.append((doi, authors, int(yr_m.group(1))))

        active_resolver = prose_resolver if resolve_prose else None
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
                parts, _ = [], set()
                for child in token.children or []:
                    if child.type in {"text", "softbreak", "hardbreak"}:
                        parts.append(child.content or " ")
                    if child.type == "link_open":
                        href = child.attrGet("href") or ""
                        link = urlsplit(href)
                        if link.scheme in ("http", "https"):
                            path_str = unquote(link.path)
                            for match in DOI.findall(path_str):
                                parts.append(" " + identifier(match) + " ")
                            if (link.hostname or "").lower() in ("arxiv.org", "www.arxiv.org"):
                                for ax in re.findall(r"(?:^|/)(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$", path_str, re.I):
                                    parts.append(" arxiv:" + ax + " ")
                            if (link.hostname or "").lower() in ("pubmed.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov"):
                                for pm in re.findall(r"(?:^|/)(?:pubmed/)?(\d{4,9})(?:/|$)", path_str):
                                    parts.append(" PMID:" + pm + " ")
                text = "".join(parts)
                yield from _yield_text_passages(relative.as_posix(), token.map[0] + 1, text, aliases, keys_meta, active_resolver, resolve_prose)

        for path in notebook_files(folder, "*.tex"):
            relative = path.relative_to(folder)
            aliases = {**keys, **{"@" + k: v for k, v in keys.items()}}
            lines = read(path).splitlines()
            for start_line, para in _tex_paragraphs(lines):
                yield from _yield_text_passages(relative.as_posix(), start_line, para, aliases, keys_meta, active_resolver, resolve_prose)

        for path in notebook_files(folder, "*.pdf"):
            relative = path.relative_to(folder)
            size = path.stat().st_size
            total += size
            if size > 5_000_000 or total > 15_000_000:
                raise ValueError("Notebook PDF exceeds the scan limit")
            extracted = _extract_pdf_text(path.read_bytes())
            aliases = {"@" + k: v for k, v in keys.items()}
            para_buf, first_ln = [], 1
            for ln_no, line in enumerate(extracted.splitlines(), start=1):
                if not line.strip():
                    if para_buf:
                        yield from _yield_text_passages(relative.as_posix(), first_ln, " ".join(para_buf), aliases, keys_meta, active_resolver, resolve_prose)
                        para_buf = []
                    continue
                if not para_buf:
                    first_ln = ln_no
                para_buf.append(line.strip())
            if para_buf:
                yield from _yield_text_passages(relative.as_posix(), first_ln, " ".join(para_buf), aliases, keys_meta, active_resolver, resolve_prose)

    if zotero_db is not None:
        yield from zotero_passages(zotero_db)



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
