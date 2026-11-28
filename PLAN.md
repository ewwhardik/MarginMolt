# MarginMolt — Design & Implementation Plan

When a paper is retracted, corrected, or flagged with an expression of concern, which claims in your research notebook rely on it?

## Completed Milestones

1. **Reciprocal Retraction & Multi-Format Ingestion (`marginmolt/sources.py`, `web/citations.mjs`, `web/references.mjs`):**
   Verified bidirectional Crossref `updated-by` / `update-to` notices (`retraction`, `expression-of-concern`, `reinstatement`, `correction`, `erratum`, `corrigendum`) enriched by `65,139` Retraction Watch shard records. Added parsers for Markdown, BibTeX (`.bib`), LaTeX (`.tex`), native FlateDecode `.pdf` text extraction (CLI & browser `DecompressionStream`), read-only `zotero.sqlite` vaults (`--zotero`), `PMID:`, `arXiv:`, bioRxiv `10.1101/`, and opt-in strict unambiguous `(Author, Year)` resolution (`--resolve-prose`).
2. **Citation-Role Diagnosis, Citation-Graph Replacements & 2-Hop Blast Radius (`marginmolt/research.py`, `web/research.mjs`):**
   Built hybrid classification, OpenAlex `cites:<wid>` graph + stemmed topic ranking with cascading Semantic Scholar & Keenable AI (`api.keenable.ai`) fallbacks, empty-S2 Keenable chain context lookup, proactive integrity signals (`CORRECTION_ON_RECORD`, `REPLICATION_AVAILABLE`, `POST_PUBLICATION_COMMENTARY`, `INFERRED_AUTHOR_YEAR`), and non-destructive unified `.diff` safe revision proposals (`marginmolt patch`, UI 1-click Apply/Copy).
3. **Autonomous Execution, MCP v2, Topic Watch & GitHub PR Audit (`web/worker.mjs`, `marginmolt/operator.py`, `marginmolt/mcp.py`, `scripts/pr_audit.py`):**
   Shipped Durable Object background scans, atomic `epoch`/`AbortController` Kill Switch with stop receipts, 6-tool interactive MCP v2 (`check_passage`, `propose_safe_rewrite`, etc.), Topic/ORCID Integrity Watch with RFC 4287 Atom 1.0 `.xml` export, HTTPS Slack/Discord/JSON webhooks, CLI `status`, and the `scripts/pr_audit.py` GitHub PR Integrity Bot.
4. **Standalone GitHub Pages Workbench & Awwwards UI (`web/client.mjs`, `web/ui.html`, `web/edition.css`, `docs/`):**
   Delivered 4-tab Input Studio (Markdown/LaTeX + `.bib` Split View, GitHub Raw URL, `.md`/`.tex`/`.pdf`/`.bib` Upload, Topic/ORCID Watch), `80,000`-char/32-DOI standalone limits, cursor spotlight cards, interactive SVG blast-radius diagrams, inline `.diff` preview/apply, and `⌘K` Command Palette deployed to GitHub Pages and Cloudflare Workers.

## Attribution & Open-Source Dependencies

- `crossref/retraction-watch-data` (CC0), Crossref REST API, OpenAlex, Semantic Scholar, Europe PMC, DataCite, Keenable AI.
- `markdown-it-py` (MIT), `bibtexparser==1.4.4` (BSD/LGPLv3), `onnxruntime` (MIT), `tokenizers` (Apache-2.0), `filelock` (Unlicense), `requests` (Apache-2.0).
- Local model weights fetched on demand from `Xenova/mobilebert-uncased-mnli` (`typeform/mobilebert-uncased-mnli`). Project code licensed under MIT.


The registry expansion adds OSV, the CVE List, PyPI, npm, openFDA, ClinicalTrials.gov, EDGAR, Federal Register and Wayback lookups to explicit domain profiles. Source identities and provider facts are separate from passage-use labels. OpenVEX and RAG exports are review artifacts. Runtime requirements are Node 22 and the existing Python dependencies. The optional eyecite parser uses the BSD-2-Clause license.
