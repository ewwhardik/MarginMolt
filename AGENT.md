# Agent design

The [hosted service](https://marginmolt.niktan.workers.dev/) runs the research workflow inside Cloudflare Durable Objects. The browser submits a notebook once; an alarm verifies evidence, calls the model, and commits the resulting queue after all passages finish. Closing the page leaves the alarm active. The hourly watch rechecks the saved text or a public GitHub Markdown revision, bounded to 48 hours. Transient source errors can trigger a retry. Researchers inspect decisions and change their review status after the run. Displayed usage estimates use reported token counts when available.

The UI and Worker source are in `web/`. Run `node web/build.mjs` to embed the dashboard in the deployable worker module and `node --test web/agent.test.mjs` to exercise the control protocol. The CLI below also supports keyless local inference.

## Local CLI

Research & Study. A timer or one-shot scan starts a read-only pass over English Markdown paragraphs. The parser extracts explicit DOI text and resolver links. Crossref must link the paper to a retraction and the retraction back to the same paper. Each matched passage goes through inference. The agent reconciles findings in a single SQLite transaction; a later scan retires obsolete findings after a successful pass. Identity includes notebook-relative path, paragraph start line, paper and notice.

## Models

- Llama 3.3 70B Instruct FP8 Fast
- openai/gpt-oss-120b (hosted quota fallback)
- MobileBERT uncased MNLI

Cloudflare is selectable with `--model cloudflare`. The default local reader uses two entailment hypotheses. A weak or close result goes to review. The local model's scores are heuristic signals. They have not been calibrated on a representative corpus of research notes. Historical labels require an explicit retraction or withdrawal term and remain visible in the reading copy. Model outputs cannot choose paths, URLs, transactions or tools.

## Supported evidence

Both engines read explicit DOIs and DOI-bearing publisher links. The hosted parser resolves numbered references, footnotes and citekeys with explicit Markdown definitions, and optionally investigates upstream bibliography entries. The local parser resolves Pandoc and Obsidian keys from DOI-bearing BibTeX entries with bibtexparser (BSD or LGPLv3). PDF, title matching and author-year inference remain outside coverage. Nearby citations in the same paragraph share context. The system checks available Crossref relations, whose coverage depends on deposited metadata. A missing relationship is an absence of verified evidence. A missing work or broken reciprocal link produces an unresolved entry. Prior findings for affected DOIs remain available. Logs distinguish recorded and live sources.

## Reproducible demo

Open the four example notes, start a scan, inspect the reading copy, then replay and inspect the committed count. Observe the different outcomes for a dependent argument, a historical mention, an ambiguous argument and a title-only match. The supplied trace was recorded against the live API with the local model. A clean clone only needs pip and initial network access.
