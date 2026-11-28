# MarginMolt

**[Open GitHub Pages App (standalone, zero daily cap)](https://ewwhardik.github.io/MarginMolt/)** · **[Hosted Cloudflare Worker](https://marginmolt.niktan.workers.dev/)** · **[Watch Operator Demo](https://github.com/ewwhardik/MarginMolt/raw/refs/heads/main/traces/operator-demo.mp4)** · **[Audit & Benchmarks](AUDIT.md)**

When a cited study is retracted, concerns a methodology flaw, or has an expression of concern, **MarginMolt** flags which specific paragraphs in your research notebook **rely on its findings**, distinguishes reliance from historical notes, traces **2-hop upstream citation chains**, scores claim-invalidation risk (`CRITICAL`, `EXPRESSION_OF_CONCERN`, `REINSTATED`, `MODERATE`), and recommends **verified non-retracted replacement studies** via OpenAlex, Semantic Scholar, and Keenable Search — all under an immediate **Kill switch** and code-enforced host/budget boundaries.

---

## Architecture & Runtime Modes

| Capability | GitHub Pages Standalone (`docs/`) | Cloudflare Worker (`web/worker.mjs`) | Python Local CLI & MCP (`marginmolt/`) |
| --- | --- | --- | --- |
| **Setup required** | Zero install / browser only | Zero install / browser session cookie | `pip install .` + `marginmolt prepare` (~28 MB) |
| **Classification model** | Deterministic local rules (`40/40` suite) + optional session-only BYO Groq/OpenAI key | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` + Groq `openai/gpt-oss-120b` fallback | Local quantized ONNX MobileBERT MNLI (`38/40` suite) or `--model cloudflare` |
| **Retraction index** | 65,139 DOIs (`docs/data/0..f.bin` decompressed in browser) + live Crossref reciprocal check | 65,139 DOIs (`INDEX` Assets binding) + live Crossref reciprocal check | 65,139 DOIs (`marginmolt/data/0..f.bin`) + live/snapshot Crossref |
| **Deep 2-hop chains & replacements** | Up to 128 cited DOIs/parent + S2 contexts + OpenAlex / S2 / Keenable AI replacements | Up to 128 cited DOIs/parent + S2 contexts + OpenAlex / S2 / Keenable AI replacements | `--deep` + `trace_citation_chain` MCP tool |
| **Automation & Watch** | Live hourly browser timer while tab open | Durable Object alarms (`1 min` -> hourly `48h`, ETag `304`, HMAC push webhooks) | `marginmolt watch --interval 3600 --emit-sidecars` |
| **Kill Switch** | Immediate `epoch` increment + `AbortController.abort()` + stop receipt | `epoch` revocation + `AbortController.abort()` + `ctx.abort({retryAlarm:false})` + discarded webhook flag | `marginmolt stop` + `STOP` latch + `enforce_stop()` process termination |

---

## Using the Web Workbench

1. **Input your material (`01 · Manuscript & Citation Input Studio`):**
   - **Markdown & `.bib`:** Paste Markdown into the line-numbered editor, use **Quick-Insert Chips** (`+ DOI`, `+ @bibkey`, `+ [^footnote]`, `+ PMID`, `+ arXiv`, `+ bioRxiv`), toggle **Split view** to author `Companion .bib` definitions side-by-side, or click any **Parsed targets** chip to jump to that citation in the editor. Presets (**Sample**, **2-hop `.bib`**, **Multi-ID**, **Clear all**) let you explore every citation path immediately.
   - **GitHub Raw URL:** Enter a public `raw.githubusercontent.com` `.md` URL (supporting both `/<branch>/` and `/refs/heads/<branch>/`) to inspect repository/branch/companion `.bib` probes with ETag `304` conditional polling.
   - **Upload `.md` / `.bib`:** Drag-and-drop Markdown notebooks (`<= 24,000` chars web) or BibTeX files (`<= 48,000` chars).
2. **Choose scope & execute:** Toggle **Deep bibliography** vs **Direct citations only**, optionally supply a session-only API key on GitHub Pages (`sessionStorage` only), press `Ctrl+Enter` / `Run notebook` (or `⌘K` Command Palette), and watch the 4-stage live telemetry pipeline (`NOTES` → `VERIFY` → `ENRICH` → `RISK`).
3. **Inspect Evidence & Export:** Review filtered passage annotations (`All`, `Needs review`, `Reviewed`, `Historical`), interactive SVG 2-hop blast-radius diagrams, claim-risk boxes, **Copy DOI** / **Copy BibTeX**, verified replacement citations (**Copy citation**), click `Line N ↗` to jump back into the editor, mark reviews complete, and download **Markdown + Mermaid Review Briefs** (`marginmolt-review-<run>.md`) or **JSON Audit Trails** (`marginmolt-audit.json`).
4. **Stop safely (`Kill switch`):** Latches `stopped`, aborts active transport/model fetches, revokes alarms and staged actions, retains the last committed queue, and emits a stop receipt. Explicitly re-arm before running again.

---

## Try Locally (< 5 Minutes)

Requires Python 3.11+:

```sh
python -m pip install -e .
marginmolt prepare
python -m marginmolt scan examples/notebook --snapshot examples/crossref.json --deep
marginmolt review
python -m marginmolt scan examples/notebook
```

The first live scan (`examples/notebook`) checks `fieldwork.md`, `history.md`, `summary.md` (classified as `dependent`, `historical`, and `dependent` in [traces/demo.jsonl](traces/demo.jsonl)), and skips the title-only `archive.md`. A replay scan commits zero changes (`updated: 0`).

### CLI, Watch, Sidecars & STDIO MCP

```sh
marginmolt scan examples/notebook --model cloudflare --deep --state .marginmolt
marginmolt watch examples/notebook --interval 3600 --deep --emit-sidecars ./sidecars --state .marginmolt
marginmolt mark <finding-id> --done --state .marginmolt
marginmolt export --state .marginmolt > audit.json
marginmolt stop --state .marginmolt
marginmolt reset --state .marginmolt
marginmolt mcp examples/notebook --state .marginmolt
```

- **Supported citation syntax:** Inline DOIs, publisher/DOI links (`[source](https://doi.org/...)`, `[preprint](https://arxiv.org/abs/...)`, `[pubmed](https://pubmed.ncbi.nlm.nih.gov/...)`), Pandoc citekeys (`[@key]`, `[see @key, p. 4]`), Obsidian wikilinks (`[[key]]`), Markdown footnotes (`[^fn]: ...`), `PMID:`, `arXiv:`, bioRxiv/medRxiv `10.1101/`, and `.bib` files.
- **Read-only guarantee:** `--emit-sidecars` creates new exclusively written Obsidian callouts (`"x"`, `[!danger]` for active risk, `[!note]` for `HISTORICAL`/`REINSTATED`) in a separate directory outside the notebook.

---

## Configuration & External APIs

See [`.env.example`](.env.example) for all optional Worker secrets and CLI environment variables:

| Variable | Provider / Role | Tier / Free Allowance |
| --- | --- | --- |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`) | Free tier (`10,000` Neurons/day); `Workers` + `Durable Objects` |
| `GROQ_API_KEY` | Groq fallback (`openai/gpt-oss-120b`) when Workers AI hits capacity | Free developer tier available |
| `KEENABLE_API_KEY` | Authenticated [Keenable AI Search](https://api.keenable.ai) (`POST /v1/search`) fallback for verified replacements; falls back to keyless `POST /v1/search/public` when unset | Keyless public (`1,000 req/hr`) + free tier (`100k req/mo`) |
| `OPENALEX_MAILTO` | Polite pool email for OpenAlex (`is_retracted:false` article search) | Free (no key required) |
| `SEMANTIC_SCHOLAR_API_KEY` | Dedicated quota for S2 `/references` citation contexts & `/paper/search` | Free (key optional) |
| `GITHUB_WEBHOOK_SECRET`, `GITHUB_WATCH_REPO`, `ALERT_WORKSPACE_ID`, `WEBHOOK_URL`, `WEBHOOK_ALLOWED_HOST` | HMAC-SHA256 verified `/api/webhook/github` push triggers & allowlisted outbound alerts (`max 4/day`) | Self-configured webhook |

Hosted public Worker workspaces enforce `24` scans and `32` inferences per browser cookie per UTC day within a service-wide `600`-scan / `600`-inference cap. For private vaults or zero shared limits, use the local CLI or the **GitHub Pages** standalone app.

---

## Verify & Deploy

```sh
python -m unittest discover -s tests -v
python tests/run_traps.py
python tests/run_benchmark.py --local
cd web && npm test && npm run build
```

- **GitHub Pages:** Built into `docs/` via `cd web && npm run build` and served directly from `main:/docs` at https://ewwhardik.github.io/MarginMolt/.
- **Cloudflare Workers:** Deploy `web/dist/worker.mjs` with `cd web && npm ci && npm test && npm run build && npm run deploy` on Node 22.12+.

Further technical documentation: [Agent design (`AGENT.md`)](AGENT.md) · [Safety limits (`SAFETY.md`)](SAFETY.md) · [Milestone plan (`PLAN.md`)](PLAN.md) · [Evaluation & operational audit (`AUDIT.md`)](AUDIT.md) · [Trap Pack results (`tests/trap-pack/RESULTS.md`)](tests/trap-pack/RESULTS.md)
