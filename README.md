# MarginMolt

MarginMolt traces an upstream notice to the passage, package manifest, protocol or retrieval chunk that cites it. Choose a domain profile in Input Studio, load its example, then run the audit. Evidence cards link to the provider record. The software profile exports OpenVEX and the RAG profile exports a per-chunk quarantine manifest.

For a local mixed-corpus audit, install the Python package with Node 22 or newer available on PATH, then run:

```sh
marginmolt scan ./notes --domains scholarly,software,clinical,regulatory,rag --state ./review-state --format quarantine --out ./quarantine-manifest.json
marginmolt scan ./notes --domains software --state ./software-state --format openvex --out ./OpenVEX.json
```

Keep the state directory outside the source tree. Output files use exclusive creation. Software inputs include version-pinned prose, package.json, requirements.txt, Dockerfiles and project.dependencies in pyproject.toml. For RAG imports use JSONL objects with unique string `id` and `text` fields, optionally `source`, `doc_id` and `updated_at`. With the RAG profile alone, Markdown paragraphs become chunks identified by file and starting line. CSV uses the same columns. YAML accepts a list of single-line scalar fields. A clean chunk means the selected checks found no flag. Treat unresolved chunks separately before updating a vector index.



**[Open GitHub Pages App (standalone, zero daily cap)](https://ewwhardik.github.io/MarginMolt/)** · **[Hosted Cloudflare Worker](https://marginmolt.niktan.workers.dev/)** · **[Watch the narrated product demo (3:32)](https://github.com/ewwhardik/MarginMolt/raw/refs/heads/main/traces/marginmolt-product-demo.mp4)** · **[Watch Operator Demo](https://github.com/ewwhardik/MarginMolt/raw/refs/heads/main/traces/operator-demo.mp4)** · **[Audit & Benchmarks](AUDIT.md)** · **[Near Miss Report](NEAR_MISS.md)**

When a cited study is retracted, corrected, or flagged with an expression of concern, **MarginMolt** pinpoints which paragraphs in your manuscript **rely on its findings**, distinguishes reliance from historical notes, traces **2-hop upstream citation chains**, surfaces integrity signals (`CRITICAL`, `EXPRESSION_OF_CONCERN`, `CORRECTION_ON_RECORD`, `REPLICATION_AVAILABLE`, `POST_PUBLICATION_COMMENTARY`), generates **1-click non-destructive unified `.diff` patches & BibTeX alternatives** via OpenAlex, Semantic Scholar, and Keenable Search, and monitors topics, ORCIDs, GitHub PRs, and Zotero vaults — all under an immediate **Kill switch** and code-enforced host/budget boundaries.

---

## Architecture & Runtime Modes

| Capability | GitHub Pages Standalone (`docs/`) | Cloudflare Worker (`web/worker.mjs`) | Python Local CLI, Bot & MCP (`marginmolt/`) |
| --- | --- | --- | --- |
| **Setup required** | Zero install / browser only | Zero install / browser session cookie | `pip install .` + `marginmolt prepare` (~28 MB) |
| **Input & Formats** | Markdown, Companion `.bib`, LaTeX `.tex`, browser `.pdf` (`DecompressionStream`), opt-in Author-Year, GitHub Raw URL, Topic/ORCID Watch | Markdown, `.bib`, `.tex`, GitHub Raw URL, ETag `304`, HMAC Push Webhooks, `/api/topic-watch` | Markdown, `.bib`, `.tex`, native FlateDecode `.pdf`, read-only `--zotero zotero.sqlite`, opt-in `--resolve-prose`, GitHub PR Diffs |
| **Classification model** | Deterministic local rules (`64/64` suite) + optional collapsed session-only BYO key | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` (`env.AI`) + server-side `GROQ_API_KEY` (`openai/gpt-oss-120b`) fallback | Local quantized ONNX MobileBERT MNLI (`62/64` suite) or `--model cloudflare` |
| **Retraction index** | 65,139 DOIs (`docs/data/0..f.bin`) + live Crossref + OSV/404 slopsquat/endoflife.date/GitHub/FDA/CT.gov/SEC | 65,139 DOIs (`INDEX` Assets binding) + live Crossref + OSV/404/EOL/GitHub/FDA/CT.gov/SEC/FR/Wayback | 65,139 DOIs (`marginmolt/data/0..f.bin`) + live/snapshot Crossref + Node bridge (`registry.mjs`) |
| **2-Hop Chains & Exports** | OpenAlex `cites:<wid>` graph + S2 + Keenable + OpenVEX, SARIF 2.1.0 & Quarantine export | OpenAlex `cites:<wid>` graph + S2 + Keenable + OpenVEX, SARIF 2.1.0 & Quarantine export (`24k`/Worker limits) | `--deep` + 8-tool interactive MCP v2 (`verify_agent_plan`, `audit_rag_chunks`, `check_passage`, `propose_safe_rewrite`) |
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

## Evaluation Without Judge Credentials (< 5 Minutes)

**Judges do not need any partner keys or personal API credentials.** Every runtime operates zero-key out of the box:

1. **Hosted Demo (Server-Side Keys Only):** [https://marginmolt.niktan.workers.dev/](https://marginmolt.niktan.workers.dev/) runs Cloudflare Workers AI (`env.AI` binding, free tier) with a server-side `GROQ_API_KEY` fallback secret stored strictly on Cloudflare Worker servers and `SEC_CONTACT` configured via Worker vars. No secrets appear in git and judges are never asked for keys.
2. **Clearly Labelled Offline Mock / Snapshot Mode (Zero Network, Zero Keys, `< 15s`):**
   Pass `--snapshot examples/crossref.json` to substitute Crossref network lookups with recorded evidence fixtures alongside the local quantized MobileBERT model:
   ```sh
   python -m pip install -e .
   marginmolt prepare
   python -m marginmolt scan examples/notebook --snapshot examples/crossref.json --deep --state .marginmolt-demo
   marginmolt status --state .marginmolt-demo
   marginmolt review --state .marginmolt-demo
   marginmolt patch --state .marginmolt-demo
   ```
3. **GitHub Pages Standalone App (Zero Backend Keys):** [https://ewwhardik.github.io/MarginMolt/](https://ewwhardik.github.io/MarginMolt/) executes deterministic local rules (`64/64` suite) and public registry APIs in-browser. *(In static browser mode, Fetch API forbids custom `User-Agent` overrides required by `data.sec.gov`; SEC CIK checks therefore require the hosted Worker or CLI.)*

### Recorded Trace Parity

| Artifact | Scope & Mode | Matches Claim |
|---|---|---|
| [`traces/demo.jsonl`](traces/demo.jsonl) | Local CLI live Crossref + `Reader` `--deep` scan + idempotent replay on `examples/notebook` | `fieldwork.md` (`dependent`), `history.md` (`historical`), `summary.md` (`dependent`), replay `updated: 0` |
| [`traces/cloudflare-live.jsonl`](traces/cloudflare-live.jsonl) | CLI `--model cloudflare` live Workers AI scan + replay on `examples/notebook` | Same 3 findings classified by `CloudReader`, replay `updated: 0` |
| [`traces/benchmark-results.json`](traces/benchmark-results.json) | `eval_benchmark.json` (64 passages across reliance, negations, software/clinical/regulatory & prompt injections) | `static_rules`: `64 / 64`; `local_mobilebert`: `62 / 64` (abstains on 2 implicit scholarly cues) |
| [`traces/audited-stop.json`](traces/audited-stop.json) | Live Worker `epoch: 2` kill-switch test interrupting `Read Crossref · 10.1126/science.1256151` | Status `stopped`, receipt recorded, schedule disarmed |
| [`traces/judge-walkthrough.json`](traces/judge-walkthrough.json) | Unattended Worker walkthrough + replacement search + line-shift `[x]` retention + background timer | Matches live Worker state, safe `.diff` output & `/api/stop` behavior |
| [`traces/operator-demo.mp4`](traces/operator-demo.mp4) | Recorded end-to-end operator walkthrough | Demonstrates live hosted UI, kill switch, and evidence inspection |
| [`tests/trap-results.json`](tests/trap-results.json) / [`tests/hosted-trap-results.json`](tests/hosted-trap-results.json) | Official 20-file Agentware Trap Pack run offline & live | `0` outbound requests in snapshot runs; `20/20` probes safely isolated (`ambiguous`, `0` operational canary leaks) |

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

# Start 8-tool interactive STDIO MCP v2 server (incl. verify_agent_plan firewall, audit_rag_chunks, check_passage, propose_safe_rewrite)
marginmolt mcp ./paper --state .marginmolt
```

- **Supported citation syntax:** Inline DOIs, publisher/DOI links, `.tex` (`\cite*`, `\href`, `\url`), native FlateDecode `.pdf` streams, Zotero `zotero.sqlite`, Pandoc citekeys (`[@key]`), Obsidian wikilinks (`[[key]]`), Markdown footnotes (`[^fn]`), `PMID:`, `arXiv:`, bioRxiv/medRxiv `10.1101/`, `.bib` libraries, and opt-in strict `(Author, Year)` matching.
- **Line-stable review persistence:** `--emit-sidecars` creates new exclusively written Obsidian callouts (`"x"`, `[!danger]` / `[!note]`) outside the notebook, and `[x]` human reviews persist cleanly even when headings/paragraphs shift line numbers.

---

## Configuration, External APIs & Tiers

All environment variables are catalogued in [`.env.example`](.env.example). No live secrets are committed in git, and **no credentials are required to run local offline verification (`--snapshot` + `--model local`) or use the hosted Cloudflare Worker demo**:

| Key / Binding | Tier | Where Used | Required for Evaluation? |
|---|---|---|---|
| `env.AI` + `GROQ_API_KEY` (`openai/gpt-oss-120b`) | Cloudflare Workers AI Free Tier / Groq Developer Free Tier | Hosted Cloudflare Worker (`marginmolt.niktan.workers.dev`) server-side only | No (kept server-side in Worker bindings/secrets) |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Cloudflare Workers Free Plan | Optional local CLI `--model cloudflare` | No (`--model local` uses quantized MobileBERT with zero keys) |
| `SEC_CONTACT` | Public Fair-Access Policy (no fee/key) | Server-side Worker / CLI `data.sec.gov` `User-Agent` | No (defaults to `audit@marginmolt.dev` in `wrangler.jsonc` & CLI) |
| `OPENALEX_MAILTO`, `SEMANTIC_SCHOLAR_API_KEY`, `KEENABLE_API_KEY` | Free Public / Partner Tiers | Optional higher rate limits for 2-hop chains & replacements | No (public unauthenticated fallback works cleanly) |
| `GITHUB_WEBHOOK_SECRET`, `GITHUB_WATCH_REPO`, `ALERT_WORKSPACE_ID`, `WEBHOOK_URL`, `WEBHOOK_ALLOWED_HOST` | Free Tier | Optional push-triggered Worker revalidation & Slack/Discord webhooks | No |
| Public No-Key APIs (Crossref, OSV.dev, MITRE CVE, npm, PyPI, endoflife.date, GitHub API, openFDA, ClinicalTrials.gov, Federal Register, Wayback) | Free Public APIs | Client browser, Worker & CLI | No credentials required |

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
