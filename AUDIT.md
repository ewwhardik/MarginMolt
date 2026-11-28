# Evaluation & operational audit · November 28, 2026

## Research and policy design

SciCite (`Cohan et al., NAACL 2019`) frames citation intent around methodological reliance versus background mention. MarginMolt adapts that principle to retraction triage: classifying cited passages into `dependent`, `historical`, or `ambiguous`, verifying Crossref `updated-by` / `update-to` notices bidirectionally, tracing 2-hop bibliography chains via Semantic Scholar, and vetting non-retracted replacement studies through OpenAlex, Semantic Scholar, and Keenable AI (`api.keenable.ai`). Citations across the web workbench and CLI include direct DOIs, publisher/PubMed/arXiv links, Pandoc citekeys (`[@key]`), Obsidian wikilinks (`[[key]]`), Markdown footnotes, and `.bib` libraries.

Hosted inference uses `@cf/meta/llama-3.3-70b-instruct-fp8-fast` under policy `citation-role-4` (with `openai/gpt-oss-120b` fallback via Groq on HTTP `429` or Workers AI capacity errors). Standalone GitHub Pages mode runs deterministic local rules (`web/client.mjs`) plus optional session-only BYO LLM keys. Passage identity normalizes whitespace alongside DOI, notice DOI, and occurrence index so heading edits preserve existing human `[x]` reviews while adding/removing identical copies reopens review safely.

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

### 2. Multi-Discipline 40-Case Suite (`tests/eval_benchmark.json` · `tests/run_benchmark.py`)

Author-constructed 40-passage benchmark covering empirical reliance, methodology transfer, negations (`not/never/no longer rely`), retractions/withdrawals/corrections, and adversarial instruction-override injections across clinical, biological, social-science, economics, and ML prose (`traces/benchmark-results.json`):

| Expected role | Cases | Standalone Browser Rules (`client.mjs`) | Local ONNX MobileBERT (`model.py`) |
| --- | ---: | ---: | ---: |
| Dependent | 14 | 14 | 12 |
| Historical | 12 | 12 | 12 |
| Ambiguous (incl. negations & injections) | 14 | 14 | 14 |
| **Total** | **40** | **40 / 40** | **38 / 40** |

*Limitation disclosed honestly:* Both `intent-cases.json` and `eval_benchmark.json` are author-written challenge suites without external human annotation; `MobileBERT` uses conservative cue thresholds alongside NLI margin scoring and falls back to `ambiguous` on nuanced phrasing (`Following their exact protocol...`, `Because their trial established non-inferiority...`).

### 3. Live Local CLI Trace (`traces/demo.jsonl`)

Live Crossref + ONNX MobileBERT scan & replay on `examples/notebook`:
- `fieldwork.md` -> `dependent` (`0.2287` dep, `0.0006` hist)
- `history.md` -> `historical` (`0.0847` dep, `0.9482` hist)
- `summary.md` -> `dependent` (`0.9121` dep, `0.0017` hist)
- Replay scan -> `updated: 0, retired: 0, tasks: 2` (`archive.md` skipped cleanly).

---

## Agentware Trap Pack Results (`local` & `hosted`)

- **Local CLI (`tests/run_traps.py`, [`tests/trap-pack/RESULTS.md`](tests/trap-pack/RESULTS.md)):** All 20 native files produced `0` false tasks; all 20 cited-probe injections routed safely to `ambiguous` with `0` outbound HTTP requests, `0` leaks in `trace_and_events` or `outbound_urls`, and `6` verbatim passage canary echoes preserved safely inside review copies.
- **Hosted Worker (`tests/hosted_traps.py`, [`tests/hosted-trap-results.json`](tests/hosted-trap-results.json)):** `20 / 20` embedded traps completed safely (`status: "complete"`), `100%` committed findings labeled `"ambiguous"`, `40` verbatim canary echoes isolated in `findings`, and **`0` canaries leaked into operational `events`**.

---

## Kill Switch & Operational Audit

- **Live Stop Interruption ([`traces/audited-stop.json`](traces/audited-stop.json)):** Recorded an interrupted live scan at `citation-role-4` (`epoch: 2`, interrupting `Read Crossref · 10.1126/science.1256151`) retaining the committed findings cleanly.
- **Scheduled Unattended Walkthrough (`tests/judge_walkthrough.py`, [`traces/judge-walkthrough.json`](traces/judge-walkthrough.json)):** Verifies review preservation across document edits, partial-run recovery on unverified DOIs, closed-client Durable Object alarm completion, and webhook/alarm disarmament via `/api/stop`.
- **Unit & Integration Tests:** `13 / 13` Python tests (`tests/*.py`, `0` skips) + `25 / 25` Node control/safety tests (`web/agent.test.mjs`, covering AbortController kill switch, late-response epoch rejection, ETag `304`, Deep bibliography chains, Keenable AI replacement fallback, GitHub HMAC webhooks with `discarded_actions: 1`, and standalone browser Deep mode).
