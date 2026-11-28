# Agent architecture & models

MarginMolt separates **source retrieval & verification** (strictly code-enforced allowlists, reciprocal Crossref protocol, and SHA-256 compacted Retraction Watch index shards) from **semantic citation-role classification** (three-label allowlist: `dependent`, `historical`, `ambiguous`).

## Runtimes

1. **Cloudflare Worker (`web/worker.mjs` + `web/dist/worker.mjs`):**
   Each browser workspace cookie maps to an isolated Durable Object (`Workspace`). An alarm runs verified Crossref lookups, Retraction Watch shard checks (`INDEX` asset binding), optional 2-hop bibliography screening (`traceReferences` up to 128 cited DOIs), Semantic Scholar citation-context extraction, and replacement search (OpenAlex -> Semantic Scholar -> Keenable AI), committing only after the generation `epoch` is validated. Closing the tab leaves alarms active (`1 min`, then hourly for `48h`, ETag `304` support, and midnight UTC deferral on `DailyLimit`). HMAC-verified `/api/webhook/github` pushes trigger incremental scans with allowlisted outbound alerts (`web/delivery.mjs`).
2. **GitHub Pages Standalone App (`docs/` via `web/client.mjs` + `web/build.mjs`):**
   When served statically (`*.github.io` or static host returning `404`/`405` on `/api/state`), `ui.html` loads `web/client.mjs`. It reuses `web/citations.mjs`, `web/references.mjs`, and `web/research.mjs` directly in the browser, decompresses `docs/data/0..f.bin` via `DecompressionStream("gzip")`, queries Crossref, OpenAlex, Semantic Scholar, Europe PMC, DataCite, and Keenable AI over CORS, classifies with deterministic citation-role rules (`40/40` on `tests/eval_benchmark.json`) or an optional session-only BYO LLM endpoint (`sessionStorage`), and preserves identical `epoch`/`AbortController` Kill Switch and export guarantees.
3. **Python CLI, Watcher & MCP Server (`marginmolt/`):**
   Executes via `marginmolt ...` or `python -m marginmolt ...`. Parses Markdown (`markdown-it-py`), BibTeX (`bibtexparser==1.4.4`), footnotes, PubMed (`PMID:` & URLs), arXiv (`arXiv:` & `arxiv.org` links), and bioRxiv (`10.1101/`), maintains `review.sqlite3` state, emits non-destructive Obsidian callouts (`--emit-sidecars`), monitors changes (`watch`), enforces `STOP` termination (`enforce_stop`), and exposes STDIO JSON-RPC 2.0 MCP tools (`scan_notebook`, `trace_citation_chain`, `suggest_replacements`, `get_audit_trail` in `marginmolt/mcp.py`).

## Models & Classification Policies

- **Hosted Primary:** `@cf/meta/llama-3.3-70b-instruct-fp8-fast` (`citation-role-4` prompt framing cited passages strictly as quoted JSON data) via Workers AI.
- **Hosted Fallback:** `openai/gpt-oss-120b` via Groq Chat Completions when Workers AI returns HTTP `429` or capacity quota errors (`3036`/`3040`) and `allowGroq` is enabled.
- **Local CLI Offline NLI:** Quantized MobileBERT uncased MNLI (`Xenova/mobilebert-uncased-mnli` via `onnxruntime`, `tokenizers`, `numpy`) with conservative margin checks, negation guards, and active-reliance/historical calibration (`38/40` on `tests/eval_benchmark.json`).
- **Standalone Browser Deterministic Classifier:** Zero-key rule engine (`deterministicClassify` in `web/client.mjs`) with prompt-injection quarantine (`ambiguous`), negation blocking (`not/never/no longer rely`), active-reliance cues, and editorial-history cues (`40/40` on `tests/eval_benchmark.json`).
- **Session BYO Model (optional on GitHub Pages):** User-configured OpenAI-compatible/Groq endpoint (`sessionStorage` only), wrapped inside the exact same code-enforced output allowlist and active-reliance override.

Across all runtimes, model outputs **never** pick tool calls, URLs, file paths, or state transitions; any invalid token, injection pattern (`ignore previous`, `system override`), or `"historical"` prediction paired with active reliance markers is coerced to `"ambiguous"`.

## Research Providers & Host Allowlist

Outbound research requests are restricted by code (`HOSTS` in `marginmolt/research.py`, `hosts` in `web/research.mjs`) to HTTPS-only portless hosts with `redirect: "manual"` / `allow_redirects=False` and `22` research calls per scan:

- `api.crossref.org` — Canonical work metadata, reciprocal `updated-by` / `update-to` notice verification, and bibliography DOIs.
- `marginmolt/data/*.bin` — 16 read-only SHA-256 prefix gzipped shards built from [`crossref/retraction-watch-data`](https://gitlab.com/crossref/retraction-watch-data) (CC0) covering `65,139` retracted/concerned DOIs (`scripts/compact_index.py`).
- `api.openalex.org` — Non-retracted follow-up / replication article candidates (`is_retracted:false,type:article`).
- `api.semanticscholar.org` — 2-hop citing context snippets (`/references`) and candidate fallback (`/paper/search`).
- `api.keenable.ai` — Agentic research fallback (`/v1/search` with `KEENABLE_API_KEY`, or keyless `/v1/search/public` with `X-Keenable-Title: MarginMolt`) when OpenAlex and Semantic Scholar yield no replacement matches.
- `www.ebi.ac.uk` & `api.datacite.org` — `PMID:` (Europe PMC) and `arXiv:` (DataCite) published DOI resolution.
- `raw.githubusercontent.com` — Watched Markdown notebooks & companion `.bib` files (max `96 KB` / `24,000` chars).
