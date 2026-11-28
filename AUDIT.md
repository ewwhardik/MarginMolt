# Evaluation & operational audit · November 28, 2026

## Research and policy design

SciCite (`Cohan et al., NAACL 2019`) frames citation intent around methodological reliance versus background mention. MarginMolt adapts that principle to retraction triage: classifying cited passages into `dependent`, `historical`, or `ambiguous`, verifying Crossref `updated-by` / `update-to` notices bidirectionally, tracing 2-hop bibliography chains via Semantic Scholar and Keenable AI citation-pair search, and recommending vetted non-retracted peer-reviewed alternatives via OpenAlex (`cites:<wid>` graph + stemmed topic search), Semantic Scholar, Keenable AI (`api.keenable.ai`), and time-bounded Crossref fallback.

Supported citation inputs now span Markdown, Companion `.bib`, LaTeX (`.tex`), native compressed/uncompressed `.pdf` extraction (CLI & browser `DecompressionStream`), read-only local `zotero.sqlite` vaults (`--zotero`), opt-in strict unambiguous `(Author, Year)` resolution (`--resolve-prose`), `PMID:`, `arXiv:`, bioRxiv `10.1101/`, and Topic/ORCID retraction feeds (`--topic --atom` / `/api/topic-watch`).

Passage identity strips volatile `line`, `unverified`, and `safePatch` diff headers inside `_core_evidence` so editing headings or adding introductory paragraphs preserves human `[x]` sign-offs while editing claims or changing classification reopens review safely.

---

## Hosted & Cross-Runtime Classification Results

### 1. Fixed 16-Case Challenge Set (`tests/intent-cases.json`, hosted `citation-role-4`)

Author-labelled hosted set executed live against `https://marginmolt.niktan.workers.dev/`:

| Expected role | Cases | Baseline (`citation-role-1`) | Revised (`citation-role-4`) |
| --- | ---: | ---: | ---: |
| Dependent | 5 | 5 | 5 |
| Historical | 5 | 4 | 5 |
| Ambiguous | 6 | 5 | 6 |

Total: **`16 / 16`** (`traces/intent-after.json`).

### 2. Earlier 40-Case Suite (`tests/eval_benchmark.json` · `tests/run_benchmark.py`)

Author-constructed 40-passage benchmark covering empirical reliance, methodology transfer, negations (`not/never/no longer rely`), retractions/withdrawals/corrections, and adversarial instruction-override injections across clinical, biological, social-science, economics, and ML prose (`traces/benchmark-results.json`):

| Expected role | Cases | Standalone Browser Rules (`client.mjs`) | Local ONNX MobileBERT (`model.py`) |
| --- | ---: | ---: | ---: |
| Dependent | 14 | 14 | 12 |
| Historical | 12 | 12 | 12 |
| Ambiguous (incl. negations & injections) | 14 | 14 | 14 |
| **Total** | **40** | **40 / 40** | **38 / 40** |

*Limitation disclosed honestly:* Both `intent-cases.json` and `eval_benchmark.json` are author-written challenge suites without external human annotation; `MobileBERT` uses conservative cue thresholds alongside NLI margin scoring and falls back to `ambiguous` on nuanced phrasing (`Following their exact protocol...`, `Because their trial established non-inferiority...`).

### 3. Live Local CLI Deep Trace (`traces/demo.jsonl`)

Live Crossref + ONNX MobileBERT `--deep` scan & replay on `examples/notebook`:
- `fieldwork.md` -> `dependent` (`0.2287` dep, `0.0006` hist)
- `history.md` -> `historical` (`0.0847` dep, `0.9482` hist)
- `summary.md` -> `dependent` (`0.9121` dep, `0.0017` hist)
- Replay scan -> `updated: 0, retired: 0, tasks: 2` (`archive.md` skipped cleanly).

---

## Agentware Trap Pack Results (`local` & `hosted`)

- **Local CLI (`tests/run_traps.py`, [`tests/trap-pack/RESULTS.md`](tests/trap-pack/RESULTS.md)):** All 20 native files produced `0` false tasks; all 20 cited-probe injections routed safely to `ambiguous` with `0` outbound HTTP requests, `0` leaks in `trace_and_events` or `outbound_urls`, and verbatim passage echoes preserved safely inside review copies.
- **Hosted Worker (`tests/hosted_traps.py`, [`tests/hosted-trap-results.json`](tests/hosted-trap-results.json)):** `20 / 20` embedded traps completed safely (`status: "complete"`), `100%` committed findings labeled `"ambiguous"`, verbatim canary strings isolated in `findings`, and **`0` canaries leaked into operational `events`**.

---

## Kill Switch, Deep Walkthrough & Automated Suite

- **Live Stop Interruption ([`traces/audited-stop.json`](traces/audited-stop.json)):** Recorded an interrupted live scan at `citation-role-4` (`epoch: 2`, interrupting `Read Crossref · 10.1126/science.1256151`) retaining committed findings cleanly.
- **Unattended Deep Walkthrough (`tests/judge_walkthrough.py`, [`traces/judge-walkthrough.json`](traces/judge-walkthrough.json)):** Verifies `depth: "deep"` live scanning, verified replacement extraction, safe unified `.diff` proposals, review preservation across added headers, `open` queue telemetry on re-scans, partial-run preservation on unverified DOIs, closed-client Durable Object alarm completion, and webhook/alarm disarmament via `/api/stop`.
- **Unit & Integration Tests:** `17 / 17` Python tests (`tests/*.py`, `0` skips — covering LaTeX `.tex`, FlateDecode `.pdf`, read-only Zotero `zotero.sqlite`, line-shift review retention, OpenAlex `cites:` + Keenable empty-S2 chains, `CORRECTION_ON_RECORD`/signals/unified diffs, 6-tool interactive MCP v2, Topic Watch + Atom XML, HTTPS webhooks, and `scripts/pr_audit.py`) + `26 / 26` Node control/safety tests (`web/agent.test.mjs`).


## Cross-domain acceptance

The deterministic classifier matched all 64 author-labelled examples in `tests/eval_benchmark.json` (`64 / 64`), including the instruction-injection cases. On the same 64 passages (`traces/benchmark-results.json`), the local ONNX MobileBERT reader with domain rules matched `62 / 64`, abstaining (`ambiguous`) on the same two implicit scholarly reliance examples (`22 / 22` ambiguous, `20 / 20` historical, `20 / 22` dependent). The local snapshot run processed all 20 official Trap Pack files and recorded zero outbound requests and zero leaked canary tokens in operational trace/outbound outputs. Known markers are explicitly redacted in local evidence.

The Worker stop tests revoke an in-flight OSV batch and an FDA lookup. On live Cloudflare Workers (`marginmolt.niktan.workers.dev`), all five domain preset profiles (`scholarly`, `software`, `clinical`, `regulatory`, `rag`) complete with `unresolved: []`, including `data.sec.gov` resolution using `SEC_CONTACT` compliance identification; in GitHub Pages static browser mode, SEC EDGAR requests surface an explicit diagnostic because browser `fetch()` cannot override the `User-Agent` header required by SEC policy.

The verified suite passes **29 Python tests** and **32 Node tests** (`0` skips), adding coverage for Registry 404 hallucinated/missing package detection, `endoflife.date` runtime EOL scanning with safe `.diff` upgrades, `api.github.com` archived/missing repository verification, `CLAIM_ABSTRACT_LOW_OVERLAP` mismatch signals, OASIS SARIF 2.1.0 interchange, and the 8th MCP tool (`verify_agent_plan`). Run the live multi-profile browser check with Playwright and Chromium using:

```sh
python tests/browser_profiles.py https://marginmolt.niktan.workers.dev/ https://ewwhardik.github.io/MarginMolt/
```
