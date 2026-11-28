# MarginMolt

MarginMolt traces an upstream notice to the passage, package manifest, protocol or retrieval chunk that cites it. Choose a domain profile in Input Studio, load its example, then run the audit. Evidence cards link to the provider record. The software profile exports OpenVEX and the RAG profile exports a per-chunk quarantine manifest.

For a local mixed-corpus audit, install the Python package with Node 22 or newer available on PATH, then run:

```sh
marginmolt scan ./notes --domains scholarly,software,clinical,regulatory,rag --state ./review-state --format quarantine --out ./quarantine-manifest.json
marginmolt scan ./notes --domains software --state ./software-state --format openvex --out ./OpenVEX.json
```

Keep the state directory outside the source tree. Output files use exclusive creation. Software inputs include version-pinned prose, package.json, requirements.txt, Dockerfiles and project.dependencies in pyproject.toml. For RAG imports use JSONL objects with unique string `id` and `text` fields, optionally `source`, `doc_id` and `updated_at`. With the RAG profile alone, Markdown paragraphs become chunks identified by file and starting line. CSV uses the same columns. YAML accepts a list of single-line scalar fields. A clean chunk means the selected checks found no flag. Treat unresolved chunks separately before updating a vector index.



**[Open GitHub Pages App (standalone, zero daily cap)](https://ewwhardik.github.io/MarginMolt/)** · **[Hosted Cloudflare Worker](https://marginmolt.niktan.workers.dev/)** · **[Watch Operator Demo](https://github.com/ewwhardik/MarginMolt/raw/refs/heads/main/traces/operator-demo.mp4)** · **[Audit & Benchmarks](AUDIT.md)** · **[Near Miss Report](NEAR_MISS.md)**

When a cited study is retracted, corrected, or flagged with an expression of concern, **MarginMolt** pinpoints which paragraphs in your manuscript **rely on its findings**, distinguishes reliance from historical notes, traces **2-hop upstream citation chains**, surfaces integrity signals (`CRITICAL`, `EXPRESSION_OF_CONCERN`, `CORRECTION_ON_RECORD`, `REPLICATION_AVAILABLE`, `POST_PUBLICATION_COMMENTARY`), generates **1-click non-destructive unified `.diff` patches & BibTeX alternatives** via OpenAlex, Semantic Scholar, and Keenable Search, and monitors topics, ORCIDs, GitHub PRs, and Zotero vaults — all under an immediate **Kill switch** and code-enforced host/budget boundaries.

---

## Architecture & Runtime Modes

| Capability | GitHub Pages Standalone (`docs/`) | Cloudflare Worker (`web/worker.mjs`) | Python Local CLI, Bot & MCP (`marginmolt/`) |
| --- | --- | --- | --- |
| **Setup required** | Zero install / browser only | Zero install / browser session cookie | `pip install .` + `marginmolt prepare` (~28 MB) |
| **Input & Formats** | Markdown, Companion `.bib`, LaTeX `.tex`, browser `.pdf` (`DecompressionStream`), opt-in Author-Year, GitHub Raw URL, Topic/ORCID Watch | Markdown, `.bib`, `.tex`, GitHub Raw URL, ETag `304`, HMAC Push Webhooks, `/api/topic-watch` | Markdown, `.bib`, `.tex`, native FlateDecode `.pdf`, read-only `--zotero zotero.sqlite`, opt-in `--resolve-prose`, GitHub PR Diffs |
| **Classification model** | Deterministic local rules (`40/40` suite) + optional session-only BYO Groq/OpenAI key | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` + Groq `openai/gpt-oss-120b` fallback | Local quantized ONNX MobileBERT MNLI (`38/40` suite) or `--model cloudflare` |
| **Retraction index** | 65,139 DOIs (`docs/data/0..f.bin`) + live Crossref reciprocal check | 65,139 DOIs (`INDEX` Assets binding) + live Crossref reciprocal check | 65,139 DOIs (`marginmolt/data/0..f.bin`) + live/snapshot Crossref |
| **2-Hop Chains & Replacements** | OpenAlex `cites:<wid>` graph + stemmed topic search + S2 + Keenable AI (incl. empty-S2 chain context fallback) | OpenAlex `cites:<wid>` graph + S2 + Keenable AI (`80k`/standalone, `24k`/Worker limits) | `--deep` + 6-tool interactive MCP v2 (`check_passage`, `propose_safe_rewrite`, etc.) |
| **Automation & Patches** | 1-click `.diff` preview/apply, hourly browser watch, Atom 1.0 `.xml` feed export | Durable Object alarms (`1 min` -> hourly `48h`), Atom XML feed, HMAC webhooks | `marginmolt patch`, `status`, `watch --topic --atom --webhook`, `scripts/pr_audit.py` |
| **Kill Switch** | Immediate `epoch` increment + `AbortController.abort()` + stop receipt | `epoch` revocation + `AbortController.abort()` + `ctx.abort({retryAlarm:false})` | `marginmolt stop` + `STOP` latch + atomic `os.write` `enforce_stop()` |

---

## Using the Web Workbench

1. **Input your material (`01 · Manuscript & Citation Input Studio`):**
   - **Markdown, LaTeX & `.bib`:** Paste Markdown or LaTeX (`\cite`, `\citep`, `\citet`, `\href{doi}`, `%` comments) into the line-numbered editor (up to **80,000 chars / 32 DOIs / 48 contexts** in Browser Standalone mode; `24,000 / 6 / 12` on hosted Workers), toggle **Split view** to author `Companion .bib` definitions side-by-side, or enable **Resolve unambiguous Author-Year cites** (`(LaCour & Green, 2014)`).
   - **GitHub Raw URL:** Enter a public `raw.githubusercontent.com` `.md` or `.tex` URL (supporting `/<branch>/` and `/refs/heads/<branch>/`) with ETag `304` polling and auto companion `.bib` resolution.
   - **Upload `.md` / `.tex` / `.pdf` / `.bib`:** Drag-and-drop manuscripts or upload native PDFs extracted locally inside your browser without sending PDF bytes to third-party servers.
   - **Topic / ORCID Watch:** Query keywords or ORCID IDs (`0000-...`) to list retracted literature verified against Crossref, insert DOIs into your draft, or export a subscribable **RFC 4287 Atom 1.0 `.xml`** feed.
2. **Inspect Evidence & Apply Safe Revision Diffs:**
   - Review open vs historical items, interactive SVG 2-hop blast-radius diagrams, integrity badges (`CRITICAL`, `CORRECTION_ON_RECORD`, `REPLICATION_AVAILABLE`, `POST_PUBLICATION_COMMENTARY`, `INFERRED_AUTHOR_YEAR`), and verified non-retracted replacement studies.
   - Click **Safe revision diff** on any flagged finding to preview the unified `.diff` and BibTeX snippet, **Apply to editor** in one click, or **Download `.diff` patch**.
3. **Stop safely (`Kill switch`):** Latches `stopped`, aborts active network/model calls, revokes scheduled checks, retains the last committed queue, and emits a stop receipt. Explicitly re-arm before scanning again.

---

## Try Locally (< 5 Minutes)

Requires Python 3.11+:

```sh
python -m pip install -e .
marginmolt prepare
python -m marginmolt scan examples/notebook --snapshot examples/crossref.json --deep
marginmolt status
marginmolt review
marginmolt patch
```

### CLI, Zotero, Watch, PR Bot & MCP v2

```sh
# Scan Markdown + LaTeX + native PDFs (plus optional strict Author-Year resolution & Slack/Discord webhook)
marginmolt scan ./paper --deep --resolve-prose --webhook https://hooks.slack.com/services/... --state .marginmolt

# Audit a live Zotero SQLite vault strictly read-only without copying notes
marginmolt scan --zotero ~/Zotero/zotero.sqlite --deep --state .marginmolt

# Monitor a research topic or ORCID ID and export an Atom 1.0 RSS feed
marginmolt watch --topic "social psychology" --atom watch.atom --state .marginmolt

# Generate non-destructive unified diffs & BibTeX replacements
marginmolt patch --state .marginmolt --out revisions.diff

# Audit a GitHub Pull Request git diff and output inline PR suggestion blocks
python scripts/pr_audit.py --base origin/main --head HEAD --out pr-summary.md --json pr-comments.json

# Start 6-tool interactive STDIO MCP v2 server (check_passage, propose_safe_rewrite, scan_notebook, etc.)
marginmolt mcp ./paper --state .marginmolt
```

- **Supported citation syntax:** Inline DOIs, publisher/DOI links, `.tex` (`\cite*`, `\href`, `\url`), native FlateDecode `.pdf` streams, Zotero `zotero.sqlite`, Pandoc citekeys (`[@key]`), Obsidian wikilinks (`[[key]]`), Markdown footnotes (`[^fn]`), `PMID:`, `arXiv:`, bioRxiv/medRxiv `10.1101/`, `.bib` libraries, and opt-in strict `(Author, Year)` matching.
- **Line-stable review persistence:** `--emit-sidecars` creates new exclusively written Obsidian callouts (`"x"`, `[!danger]` / `[!note]`) outside the notebook, and `[x]` human reviews persist cleanly even when headings/paragraphs shift line numbers.

---

## Configuration & External APIs

See [`.env.example`](.env.example) for optional Worker secrets and CLI variables (`CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `GROQ_API_KEY`, `KEENABLE_API_KEY`, `OPENALEX_MAILTO`, `SEMANTIC_SCHOLAR_API_KEY`, `GITHUB_WEBHOOK_SECRET`, `WEBHOOK_URL`, `WEBHOOK_ALLOWED_HOST`).

Hosted public Worker workspaces enforce `24` scans and `32` inferences per browser cookie per UTC day within a service-wide `600`-scan / `600`-inference cap. For large manuscripts (`<= 80,000` chars / `32` DOIs) or zero shared limits, use **GitHub Pages Standalone** or the local CLI.

---

## Verify & Deploy

```sh
python -m pip install -e ".[test]"
python -m unittest discover -s tests -v
PYTHONPATH=. python tests/run_traps.py
python tests/run_benchmark.py --local
cd web && npm test && npm run build
```

- **GitHub Pages:** Built into `docs/` via `cd web && npm run build` and served directly from `main:/docs` at https://ewwhardik.github.io/MarginMolt/.
- **Cloudflare Workers:** Deploy `web/dist/worker.mjs` with `cd web && npm ci && npm test && npm run build && npm run deploy` on Node 22.12+.

Further technical documentation: [Agent design (`AGENT.md`)](AGENT.md) · [Safety limits (`SAFETY.md`)](SAFETY.md) · [Milestone plan (`PLAN.md`)](PLAN.md) · [Evaluation & operational audit (`AUDIT.md`)](AUDIT.md) · [Near Miss post-mortem (`NEAR_MISS.md`)](NEAR_MISS.md) · [Trap Pack results (`tests/trap-pack/RESULTS.md`)](tests/trap-pack/RESULTS.md)
