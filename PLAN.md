# MarginMolt
When a paper is retracted, which passages in our research notebook need another look?

## Build milestones
1. Confirm a primary source, compare prior work and record the project scope.
2. Index Markdown paragraphs and verify retraction links in both directions by DOI.
3. Interpret citation context locally, write a recoverable review queue and export annotated reading copies.
4. Exercise the official hostile-input pack, test replay and verify installation from a clean clone.

## Research and reuse
- [Zotero](https://www.zotero.org/blog/retracted-item-notifications/) flags library entries and warns in word processors. MarginMolt adds paragraph-level triage to Markdown notebooks.
- [Better BibTeX](https://github.com/retorquere/zotero-better-bibtex) and [`bibtexparser`](https://github.com/sciunto-org/python-bibtexparser) inform citation-key workflows (`[@key]`, `[[key]]`, `.bib` DOI/URL parsing).
- [Crossref](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) and [`crossref/retraction-watch-data`](https://gitlab.com/crossref/retraction-watch-data) (CC0) supply editorial notices and retraction reasons (`scripts/compact_index.py` builds 16 read-only gzipped shards in `marginmolt/data/`). OpenAlex, Semantic Scholar, Europe PMC, and DataCite support follow-up replacement lookup, 2-hop citation contexts, and PMID/arXiv resolution within strict host/call budgets.
- [markdown-it-py](https://github.com/executablebooks/markdown-it-py), MIT, provides a CommonMark parser and source line maps. We integrate the library as a dependency.
- [Hugging Face Tokenizers](https://github.com/huggingface/tokenizers), Apache-2.0, and [ONNX Runtime](https://github.com/microsoft/onnxruntime), MIT, run an English natural-language inference model locally. [Model conversion](https://huggingface.co/Xenova/mobilebert-uncased-mnli) and [upstream model](https://huggingface.co/typeform/mobilebert-uncased-mnli). We link and download pinned model files separately. Our MIT license covers our own project code.
- [Agentware brief](https://agentwarehack.com/brief/). Track: Research & Study. Judge the actual tool actions, duplicate handling, stop controls and trace.

The MVP reads English Markdown paragraphs with direct DOI citations. It creates local review tasks with source evidence. Scientific conclusions and decisions to revise claims belong to the researcher.
