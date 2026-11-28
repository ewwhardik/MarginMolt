# Agent design

Research & Study. A timer or one-shot scan starts a read-only pass over English Markdown paragraphs. The parser extracts explicit DOI text and resolver links. Crossref must link the paper to a retraction and the retraction back to the same paper. Each matched passage goes through inference. The agent reconciles findings in a single SQLite transaction; a later scan retires obsolete findings after a successful pass. Identity includes notebook-relative path, paragraph start line, paper and notice.

## Models

- Llama 3.3 70B Instruct FP8 Fast
- MobileBERT uncased MNLI

Cloudflare is selectable with `--model cloudflare`. The default local reader uses two entailment hypotheses. A weak or close result goes to review. The local model's scores are heuristic signals. They have not been calibrated on a representative corpus of research notes. Historical labels require an explicit retraction or withdrawal term and remain visible in the reading copy. Model outputs cannot choose paths, URLs, transactions or tools.

## Supported evidence

Paragraphs with direct DOI text or standard DOI resolver links. Bibliography keys, PDFs, footnote resolution, non-English prose and title matching need separate support. Nearby citations in the same paragraph share context. The system checks available Crossref relations, whose coverage depends on deposited metadata. A missing relationship is an absence of verified evidence. A missing work, broken reciprocal link or unavailable service stops reconciliation. Logs distinguish recorded and live sources.

## Reproducible demo

Open the four example notes, start a scan, inspect the reading copy, then replay and inspect the committed count. Observe the different outcomes for a dependent argument, a historical mention, an ambiguous argument and a title-only match. The supplied trace was recorded against the live API with the local model. A clean clone only needs pip and initial network access.
