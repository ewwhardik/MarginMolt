# MarginMolt — Design & Implementation Plan

When a paper is retracted, corrected, or flagged with an expression of concern, which claims in your research notebook rely on it?

## Completed Milestones

1. **Reciprocal Retraction & Citation Parsing (`marginmolt/sources.py`, `web/citations.mjs`, `web/references.mjs`):**
   Verified bidirectional Crossref `updated-by` / `update-to` relations (`retraction`, `expression-of-concern`, `reinstatement`, `correction`) enriched by `65,139` compacted Retraction Watch records (`marginmolt/data/0..f.bin`). Resolved inline DOIs, publisher links, BibTeX (`[@key]`, `[[key]]`, `.bib`), Markdown footnotes, `PMID:` / PubMed links, `arXiv:` / `arxiv.org` links, and bioRxiv preprints (`10.1101/`).
2. **Citation-Role Diagnosis & 2-Hop Blast Radius (`marginmolt/research.py`, `web/research.mjs`):**
   Classified reliance (`dependent`, `historical`, `ambiguous`), mapped retraction reasons and claims to risk levels (`CRITICAL`, `EXPRESSION_OF_CONCERN`, `REINSTATED`, `MODERATE`, `HISTORICAL`), screened up to `128` upstream bibliography DOIs per cited paper with Semantic Scholar citation contexts, and searched vetted non-retracted replacements via OpenAlex, Semantic Scholar, and Keenable AI (`api.keenable.ai`).
3. **Autonomous Execution, Kill Switch & STDIO MCP (`web/worker.mjs`, `web/delivery.mjs`, `marginmolt/operator.py`, `marginmolt/mcp.py`):**
   Built Durable Object background scans with hourly/ETag/`304`/HMAC-webhook monitoring, immediate `epoch`/`AbortController` Kill Switch termination with stop receipts and `discarded_actions`, Obsidian sidecars, Review Brief (`review-brief.md` + Mermaid graph), JSON audit exports, and 4 MCP tools.
4. **Standalone GitHub Pages Workbench & Awwwards/Dribbble UI (`web/client.mjs`, `web/ui.html`, `web/edition.css`, `docs/`):**
   Shipped a dedicated full-width **Input Studio** (3 intake tabs, line-number gutter, side-by-side `.bib` split view, quick-insert chips, live preflight telemetry), cursor spotlight cards, animated SVG pipeline/chain visualizations, `⌘K` Command Palette, and zero-quota GitHub Pages deployment (`https://ewwhardik.github.io/MarginMolt/`).

## Attribution & Open-Source Dependencies

- `crossref/retraction-watch-data` (CC0), Crossref REST API, OpenAlex, Semantic Scholar, Europe PMC, DataCite, Keenable AI.
- `markdown-it-py` (MIT), `bibtexparser==1.4.4` (BSD/LGPLv3), `onnxruntime` (MIT), `tokenizers` (Apache-2.0), `filelock` (Unlicense), `requests` (Apache-2.0).
- Local model weights fetched on demand from `Xenova/mobilebert-uncased-mnli` (`typeform/mobilebert-uncased-mnli`). Project code licensed under MIT.
