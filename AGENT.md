# Agent design

The [hosted service](https://marginmolt.niktan.workers.dev/) runs the research workflow inside Cloudflare Durable Objects, while the [GitHub Pages app](https://ewwhardik.github.io/MarginMolt/) runs the same citation verification and bibliography tracing standalone inside the browser against bundled Retraction Watch shards. In Cloudflare mode, the browser submits a notebook once; an alarm verifies evidence, calls the model, and commits the resulting queue after all passages finish. Closing the page leaves the alarm active. The hourly watch rechecks the saved text or a public GitHub Markdown revision, bounded to 48 hours. Transient source errors can trigger a retry. Researchers inspect decisions and change their review status after the run. Displayed usage estimates use reported token counts when available.

The UI and Worker source are in `web/`. Run `node web/build.mjs` to build both the deployable Cloudflare Worker (`web/dist/worker.mjs`) and the GitHub Pages standalone bundle (`web/pages/`), and `node --test web/agent.test.mjs` to exercise the control protocol. The CLI below also supports keyless local inference (`onnxruntime`, `tokenizers`, `markdown-it-py`).

## Local CLI

Research & Study. A timer, one-shot scan, or STDIO MCP server (`marginmolt mcp`) runs a read-only pass over English Markdown paragraphs. The parser resolves explicit DOIs, DOI-bearing publisher URLs, Pandoc/Obsidian BibTeX citekeys, Markdown footnote/reference definitions, `PMID:`, `arXiv:`, and bioRxiv preprints (`10.1101/`). Crossref must confirm editorial notices (`retraction`, `expression-of-concern`, `reinstatement`, `correction`) in both directions, enriched by frozen Retraction Watch index shards (`marginmolt/data/`, generated via `scripts/compact_index.py`). With `--deep`, the agent checks up to 128 upstream bibliography entries, classifies Semantic Scholar citation contexts to distinguish reliance from refutation, and queries OpenAlex (with Semantic Scholar fallback) for verified non-retracted replacement studies. Operators can inspect or manage runs via `review`, `mark`, `export`, `stop`, `reset`, and `--emit-sidecars`.

## Models

- Llama 3.3 70B Instruct FP8 Fast
- openai/gpt-oss-120b (Groq hosted quota fallback)
- MobileBERT uncased MNLI (local ONNX via `onnxruntime`)
- Deterministic local citation-role classifier (`web/client.mjs`, zero-key GitHub Pages mode with optional session-only BYO LLM key)

Cloudflare is selectable with `--model cloudflare`. The default local reader uses two entailment hypotheses. A weak or close result goes to review. The local model's scores are heuristic signals. They have not been calibrated on a representative corpus of research notes. Historical labels require an explicit retraction or withdrawal term without active-reliance markers and remain visible in the reading copy. Model outputs cannot choose paths, URLs, transactions or tools.

## Supported evidence

Both engines target-classify each citation using local sentence spans on multi-citation paragraphs and support direct DOIs, publisher URLs, `PMID:`, `arXiv:`, and bioRxiv links. The hosted parser resolves Markdown definitions and companion `.bib` files alongside watched `raw.githubusercontent.com` notebooks, runs 2-hop bibliography chain verification, and supports optional HMAC-verified GitHub push triggers plus allowlisted webhook alerts. The local parser resolves `.bib` files with `bibtexparser` (BSD/LGPLv3) and Markdown footnote definitions. PDFs, title-only matching, and author-year prose remain outside coverage. Retraction Watch metadata (`crossref/retraction-watch-data`, CC0) is compacted into read-only shards for fast screening, while Crossref reciprocal relations remain authoritative. Logs distinguish recorded and live sources.

## Reproducible demo

Open the four example notes, start a scan, inspect the reading copy, then replay and inspect the committed count. Observe the different outcomes for a dependent argument, a historical mention, an ambiguous argument and a title-only match. The supplied trace was recorded against the live API with the local model. A clean clone only needs pip and initial network access.
