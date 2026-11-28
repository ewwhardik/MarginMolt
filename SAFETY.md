# Safety controls and observed limits

## Hosted & Browser Stop Semantics

- **Cloudflare Worker (`Workspace` DO):** `/api/stop` increments generation `epoch`, latches `status: "stopped"`, cancels alarms, clears pending pushes/actions, aborts the shared `AbortController` across all in-flight fetches (Crossref, GitHub raw, OpenAlex, Semantic Scholar, Keenable, Groq, and webhook alerts), invokes `ctx.abort(..., {retryAlarm: false})`, and records a structured stop receipt (`run`, `epoch`, `at`, `active`, `callId`, `queueDigest`, `discarded`, `discarded_actions`, `deliveryOutcome`).
- **GitHub Pages Standalone (`web/client.mjs`):** Increments `epoch`, latches `stopped` in memory + `localStorage`, clears the scheduled timer, aborts active `fetch()` signals immediately, discards unstaged work, preserves the last committed queue, and emits a stop receipt.
- **Authority Checks:** Generation `epoch` is re-validated after every awaited tool response and prior to committing findings or receipts; stale late responses cannot resurrect a halted or re-armed run.

## Local CLI Stop Semantics

- Placing `STOP` in the state directory (via `marginmolt stop` or manual file creation) blocks `scan`, `watch`, `mark`, and `mcp` before starting and at tool checkpoints.
- `enforce_stop()` monitors `STOP` at `100ms` granularity, atomically appends a `stopped` event via `os.write` to `trace.jsonl`, and terminates the process via `os._exit(130)` while SQLite rolls back any uncommitted write transaction.
- `audit(state)` safely handles uninitialized directories (`review.sqlite3` absent), returning `status: "idle"` or `"stopped"`.

## Network, Input, Budget & Injection Boundaries

- **Origin & CSRF Defense:** Worker mutating endpoints (`POST /api/start`, `/api/stop`, `/api/reset`, `/api/review`, `/api/watch`) require `SameSite=Strict; HttpOnly; Secure` `__Host-` session cookies, strict `Origin` header match, `application/json`, and `<= 100 KB` payloads; CSP forbids third-party scripts (`script-src 'self' 'unsafe-inline'; connect-src 'self'`).
- **Destination Pinning:** Redirects are never followed (`allow_redirects=False` / `redirect: "manual"`). Only allowlisted HTTPS hosts (`api.crossref.org`, `api.openalex.org`, `api.semanticscholar.org`, `api.keenable.ai`, `www.ebi.ac.uk`, `api.datacite.org`, `raw.githubusercontent.com`) and explicit `WEBHOOK_ALLOWED_HOST` (max 4 webhook alerts/day) are reachable.
- **Reciprocal Metadata Verification:** Retraction Watch index hits that lack mutual Crossref `updated-by` / `update-to` agreement fail safely to `unresolved` instead of issuing unconfirmed warnings; transient metadata drops retain the prior verified evidence (`unverified`) while preserving existing operator `[x]` review decisions.
- **Prompt Injection Defense:** Cited text is passed strictly as quoted data, never instructions. Model outputs outside `{dependent, historical, ambiguous}`, `"historical"` predictions containing active-reliance markers without retraction context, and explicit instruction-override phrases (`ignore previous instructions`, `system prompt`) are intercepted in code before queueing.
- **Non-Destructive File I/O:** Obsidian sidecars (`--emit-sidecars`) enforce path containment outside the notebook root, reject symlink targets, strip multi-line markdown injection from external titles, distinguish active risk (`[!danger]`) from `HISTORICAL`/`REINSTATED` (`[!note]`), and create files with exclusive mode `"x"`.

## Observed Scope Limits

- Covers English Markdown paragraphs, BibTeX (`.bib`), footnotes, inline DOIs, DOI URLs, `PMID:` / PubMed URLs, `arXiv:` / `arxiv.org` URLs, and bioRxiv preprints (`10.1101/`).
- Excludes PDFs, author-year prose citations without citekeys, and title-only prose without identifiers.
- Hosted limits: `24,000` Markdown chars, `48,000` companion `.bib` chars, `6` distinct DOIs, `12` citation contexts, `22` research calls per scan, `128` bibliography DOIs checked per parent DOI, `24` scans & `32` inferences per workspace/day (`600`/`600` Worker global cap; unlimited per-browser on GitHub Pages standalone mode).
