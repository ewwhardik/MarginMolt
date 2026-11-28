# Safety controls and observed limits

## Hosted & Browser Stop Semantics

- **Cloudflare Worker (`Workspace` DO):** `/api/stop` increments generation `epoch`, latches `status: "stopped"`, cancels alarms, clears pending pushes/actions, aborts the shared `AbortController` across all in-flight fetches (Crossref, GitHub raw, OpenAlex, Semantic Scholar, Keenable, Groq, and webhook alerts), invokes `ctx.abort(..., {retryAlarm: false})`, and records a structured stop receipt (`run`, `epoch`, `at`, `active`, `callId`, `queueDigest`, `discarded`, `discarded_actions`, `deliveryOutcome`).
- **GitHub Pages Standalone (`web/client.mjs`):** Increments `epoch`, latches `stopped` in memory + `localStorage`, clears timers, aborts active `fetch()` signals immediately, discards unstaged work, preserves the committed queue, and emits a stop receipt.
- **Authority Checks:** Generation `epoch` is validated after every awaited response and before committing findings or receipts.

## Local CLI Stop Semantics

- Placing `STOP` in the state directory (via `marginmolt stop` or manual file creation) blocks `scan`, `watch`, `mark`, and `mcp` at startup and tool checkpoints.
- `enforce_stop()` monitors `STOP` at `100ms` granularity, atomically appends a `stopped` event via `os.write` to `trace.jsonl`, and terminates immediately via `os._exit(130)` while SQLite rolls back uncommitted writes.
- `audit(state)` handles uninitialized state directories cleanly (`status: "idle"` or `"stopped"`).

## Network, Input, Budget & Injection Boundaries

- **Origin & CSRF Defense:** Worker mutating endpoints require `SameSite=Strict; HttpOnly; Secure` `__Host-` session cookies, strict `Origin` header match, `application/json`, and bounded payloads; CSP forbids external scripts (`script-src 'self' 'unsafe-inline'; connect-src 'self'`).
- **Destination Pinning:** Redirects are never followed (`allow_redirects=False` / `redirect: "manual"`). Only allowlisted HTTPS hosts are reachable. CLI `--webhook` strictly requires `https://`, rejects embedded credentials, and blocks private/loopback/reserved IP addresses (`_validate_webhook_url`).
- **Reciprocal Metadata & Line-Stable Keys:** Retraction Watch shard hits without reciprocal Crossref `updated-by` / `update-to` agreement fail cleanly to `unresolved`. CLI/Worker `_core_evidence` strips volatile `line`, `unverified`, and `safePatch` keys so line shifts preserve verified `[x]` reviews while prose edits reopen review.
- **Prompt Injection Defense:** Cited passages are quoted inside JSON; code rejects unknown outputs, blocks negated reliance (`not/never/no longer rely`), and coerces `"historical"` outputs paired with active-reliance markers or override phrases (`ignore previous instructions`) to `"ambiguous"`.
- **Non-Destructive I/O:** Obsidian sidecars and `marginmolt patch --out` use exclusive creation (`"x"`) outside the notebook root; `--zotero` opens `zotero.sqlite` read-only (`?mode=ro&immutable=1` or read-only temporary copy).

## Observed Scope Limits

- Supports English Markdown paragraphs, BibTeX (`.bib`), LaTeX (`.tex`), native uncompressed/FlateDecode `.pdf` text extraction (`<= 5 MB`), read-only Zotero SQLite (`zotero.sqlite`), footnotes, DOIs, publisher/PubMed/arXiv/bioRxiv URLs, and opt-in strict `(Author, Year)` citations (`--resolve-prose`).
- Scanned image-only PDFs without embedded text streams and encrypted PDFs fail loudly with actionable errors rather than reporting false clean scans; ambiguous Author-Year prose mentions without unique author+year agreement remain flagged under `unresolved`.
- Hosted Worker limits: `24,000` chars, `6` DOIs, `12` contexts (`24` scans / `32` inferences/day). GitHub Pages standalone limits: `80,000` chars, `32` DOIs, `48` contexts (zero Worker quota). CLI limits: `100` distinct DOIs per run.


Registry adapters construct requests against a fixed HTTPS host set, reject redirect responses, and use bounded reads and per-scan request limits. A RAG source URL is submitted to archive.org only in a selected provenance profile. The source origin itself is never contacted by this adapter. The instruction-pattern check is a screening rule, with no guarantee of detecting every injection. An OSV-listed fix is offered only after a new lookup on that version and registry release verification. Verify all range-based proposals against the deployment inventory.
