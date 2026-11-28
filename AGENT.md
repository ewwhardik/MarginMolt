# Agent architecture & models

MarginMolt separates **source retrieval & verification** (code-enforced allowlists, reciprocal Crossref verification, SHA-256 compacted Retraction Watch shards) from **semantic citation-role classification** (three-label allowlist: `dependent`, `historical`, `ambiguous`).

## Runtimes

1. **Cloudflare Worker (`web/worker.mjs` + `web/dist/worker.mjs`):**
   Each browser workspace cookie maps to an isolated Durable Object (`Workspace`). Background alarms run Crossref reciprocal verification, shard checks (`INDEX`), 2-hop bibliography tracing (`traceReferences`), Semantic Scholar / Keenable AI citation-context retrieval, OpenAlex `cites:<wid>` / S2 / Keenable replacement discovery, integrity signal derivation, and safe unified `.diff` proposals before committing under generation `epoch` validation. `/api/topic-watch` supports keyword/ORCID retraction feeds (`buildAtomFeed`), and `/api/webhook/github` accepts HMAC-verified push triggers.
2. **GitHub Pages Standalone App (`docs/` via `web/client.mjs` + `web/build.mjs`):**
   When served statically (`*.github.io` or static host returning `404`/`405` on `/api/state`), `ui.html` loads `web/client.mjs` directly in the browser. It parses Markdown, LaTeX `.tex`, companion `.bib`, opt-in Author-Year prose, and native `.pdf` files (`DecompressionStream("deflate")`) with standalone limits (`80,000` chars, `32` DOIs, `48` citation contexts), classifies via deterministic rules (`40/40`) or an optional session-only BYO LLM endpoint (`sessionStorage`), and preserves identical Kill Switch and diff export behavior.
3. **Python CLI, PR Audit Bot & MCP v2 (`marginmolt/`, `scripts/pr_audit.py`):**
   Scans Markdown, LaTeX (`.tex`), native FlateDecode `.pdf` files, `.bib` libraries, opt-in unambiguous `(Author, Year)` references (`--resolve-prose`), and read-only `zotero.sqlite` vaults (`--zotero`), preserves human `[x]` review decisions across line shifts in `review.sqlite3`, writes non-destructive Obsidian callouts and `.diff` patches (`marginmolt patch`), audits git PR diffs (`scripts/pr_audit.py`), serves Topic/ORCID Atom feeds (`--topic --atom`), dispatches HTTPS Slack/Discord/JSON alerts (`--webhook`), and exposes a 6-tool interactive STDIO MCP v2 server (`marginmolt/mcp.py`).

## MCP v2 Tools (`marginmolt/mcp.py`)

- `scan_notebook` (`{ deep?, resolve_prose? }`) — Scans configured workspace and commits findings.
- `trace_citation_chain` (`{ doi? }`) — Traces 2-hop citation chains for the workspace or a targeted DOI.
- `suggest_replacements` (`{ doi? }`) — Returns verified non-retracted replacements for flagged works or a targeted DOI.
- `check_passage` (`{ text, doi? }`) — Classifies an arbitrary passage live against Crossref notices and replacements without mutating workspace files.
- `propose_safe_rewrite` (`{ finding_id? | text, doi? }`) — Emits a non-destructive unified `.diff` and BibTeX alternative.
- `get_audit_trail` (`{ limit? }`) — Returns workspace findings, risk badges, and events.

## Research Providers & Host Allowlist

Outbound research requests are restricted (`HOSTS` in `marginmolt/research.py`, `hosts` in `web/research.mjs`) to portless HTTPS endpoints (`allow_redirects=False` / `redirect: "manual"`, `36` calls per scan):

- `api.crossref.org` — Reciprocal `updated-by` / `update-to` notice verification, publication metadata, and bibliography DOIs.
- `marginmolt/data/*.bin` — 16 read-only SHA-256 gzip shards (`65,139` notices from CC0 [`crossref/retraction-watch-data`](https://gitlab.com/crossref/retraction-watch-data)).
- `api.openalex.org` — `cites:<work_id>` graph lookup, stemmed article search (`is_retracted:false,type:article`), strict Author-Year resolution, and Topic/ORCID retraction feeds (`is_retracted:true`).
- `api.semanticscholar.org` — 2-hop citing context snippets (`/references`) and candidate fallback (`/paper/search`).
- `api.keenable.ai` — Keyed (`/v1/search`) or keyless public (`/v1/search/public`) fallback for both replacement DOIs and empty-S2 2-hop chain context snippets.
- `www.ebi.ac.uk`, `api.datacite.org`, `raw.githubusercontent.com` — `PMID:` resolution, `arXiv:` resolution, and watched GitHub `.md`/`.tex`/`.bib` polling.
