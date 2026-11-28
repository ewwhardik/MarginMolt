# MarginMolt

[Open the GitHub Pages app (no account / zero daily limit)](https://ewwhardik.github.io/MarginMolt/) · [Hosted Cloudflare Worker](https://marginmolt.niktan.workers.dev/) · [Watch the operator demo](https://github.com/ewwhardik/MarginMolt/raw/refs/heads/main/traces/operator-demo.mp4)

[Model evaluation, researcher-role walkthrough and operational audit](AUDIT.md)

## Use the web workbench

Choose **Run live demo** to check a real retracted paper in a separate sample workspace. For your own Markdown, choose **Check my notebook**, paste Markdown or drag-and-drop `.md` and `.bib` files directly into the workspace (or use presets), and select **Run notebook**. On **GitHub Pages**, MarginMolt runs standalone inside your browser against bundled 65k Retraction Watch shards plus live Crossref, OpenAlex, Semantic Scholar, Europe PMC, and DataCite APIs with zero shared daily cap (and supports an optional session-only Groq/OpenAI-compatible key). On the **Cloudflare Worker**, scans execute inside Durable Objects with hourly background alarms and optional HMAC GitHub push alerts. Open **Evidence** to inspect passages, claim-risk diagnoses (`CRITICAL`, `EXPRESSION_OF_CONCERN`, `REINSTATED`, `MODERATE`), 2-hop bibliography chains, and non-retracted replacement studies.

**Kill switch** latches the workspace, revokes the current run, clears its schedule and discards staged findings. Re-arm explicitly to permit another run. The audit view exports machine-readable evidence. [Audited stop receipt](traces/audited-stop.json)

Hosted Worker workspaces use a browser-scoped cookie (`24` scans and `32` assessments/workspace/UTC day within a shared `600`-call global cap). Hosted inputs are stored on Cloudflare, with matched passages sent to Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`) or optional Groq fallback (`openai/gpt-oss-120b`). For confidential vaults or offline inference, use GitHub Pages standalone mode or the local Python CLI.

A paper in your research notebook was retracted. MarginMolt checks which passages rely on it, records review tasks with the original excerpts and links each one to its retraction notice. Historical mentions appear separately in the reading copy. The source notebook stays in the researcher's hands.

## Hosted bibliography investigation

In the [live workspace](https://marginmolt.niktan.workers.dev), choose **Citations and their bibliographies** or run the live demo. The agent collects reference DOIs from the papers cited in your notebook, prioritizes links to verified retractions already found, then investigates across the bibliographies in turn. It checks up to six distinct upstream sources and follows reciprocal retraction notices. The Evidence view links notebook lines, citing papers, referenced papers and notices. Expand **Sources and coverage** or download the review brief to see missing metadata and how many references were selected. A verified citation path is a lead for reading the citing paper in context.

To monitor a changing file, enter a public raw.githubusercontent.com Markdown URL and run it once. Enable scheduled monitoring to fetch new revisions and recheck retraction metadata even when the source is unchanged. Markdown footnotes and reference definitions can associate a DOI with multiple passages, for example `Claim [^study]` with `[^study]: https://doi.org/10.1126/science.1256151` on a separate line.

A scheduled review repeats the saved scope and provider settings. Workers AI uses `@cf/meta/llama-3.3-70b-instruct-fp8-fast`. When the fallback is enabled and Workers AI returns a quota or capacity error, Groq uses `openai/gpt-oss-120b`. The shared application budget and kill switch cover both providers. Configure the optional fallback on another deployment with `npx wrangler secret put GROQ_API_KEY` from `web/`.

## Try the example

Use Python 3.11 or newer in a virtual environment. From a clone:

```sh
python -m pip install .
marginmolt prepare
marginmolt scan examples/notebook
marginmolt review
marginmolt scan examples/notebook
```

The first scan checks live Crossref metadata for a real social-science retraction. The notebook contains original illustrative prose. In the recorded local run, two passages entered the queue, one as ambiguous, and one mention was recorded as historical. A title-only mention created no finding. The second scan reports zero changes. Each review entry identifies the file, line, passage, paper and notice. Use `marginmolt review > review.txt` to export a reading copy outside the notebook.

The local model downloads about 28 MB once. To demonstrate the same tool actions with recorded metadata after preparing the model, add `--snapshot examples/crossref.json` to the scan. Local inference needs no paid key. The example snapshot contains only the two relevant works; use live lookup for your own notebook.

## Workers AI

Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in your shell. The Workers AI token template is documented in the [Cloudflare REST guide](https://developers.cloudflare.com/workers-ai/get-started/rest-api/). Selecting this mode sends matching paragraph text to Cloudflare and uses your account quota.

```sh
marginmolt scan examples/notebook --model cloudflare
marginmolt review
```

## Leave it running

The [live cloud trace](traces/cloudflare-live.jsonl) shows the initial scan and a replay using Workers AI.

```sh
marginmolt watch examples/notebook --interval 3600
```

The local scanner resolves Pandoc citekeys (`[@Field2014]`, `[see @Field2014, p. 4]`), Obsidian links (`[[Field2014]]`), Markdown footnotes (`[^study]`), `PMID:`, `arXiv:`, and bioRxiv preprints against `.bib` files and Crossref/Europe PMC/DataCite relations. Add `--deep` to run 2-hop bibliography chain checks and verified replacement lookups, and `--emit-sidecars DIR` in `watch` to write non-destructive Obsidian callouts outside the notebook.

The local watcher writes `review-brief.md` to its state directory after each scan. Manage the local workspace with:

```sh
marginmolt mark <finding-id> --state .marginmolt
marginmolt export --state .marginmolt > audit.json
marginmolt stop --state .marginmolt
marginmolt reset --state .marginmolt
marginmolt mcp examples/notebook --state .marginmolt
```

Runs emit JSON events to stdout and append them to `.marginmolt/trace.jsonl`. Place an empty file named `STOP` in the state directory to stop at a checkpoint. Remove it and rerun to resume. Each notebook needs its own private `--state` directory outside the notebook. The state contains verbatim research excerpts. A failed run leaves the previous queue available. Watch exits after an unrecoverable error and reports the cause.

## Verify

```sh
python -m unittest discover -s tests
python tests/run_traps.py
```

The [research and plan](PLAN.md), [agent design](AGENT.md), [safety limits](SAFETY.md), [two live scan traces](traces/demo.jsonl), and [per-file Trap Pack results and traces](tests/trap-pack/RESULTS.md) accompany the implementation.

## Deploy on GitHub Pages or Cloudflare Workers

- **GitHub Pages (zero-secret standalone static deploy):** Built into `docs/` by `cd web && npm run build` (`docs/index.html`, `docs/client.mjs`, `docs/citations.mjs`, `docs/references.mjs`, `docs/research.mjs`, and compressed `docs/data/*.bin` Retraction Watch shards) and served directly from `main:/docs` at `https://ewwhardik.github.io/MarginMolt/`.
- **Cloudflare Workers (server DO + Workers AI + HMAC webhook):** From `web/` with Node 22.12+, run `npm ci && npm test && npm run build && npm run deploy` with an authorized Cloudflare account. Optional environment variables and Worker secrets are listed in [`.env.example`](.env.example) (`OPENALEX_MAILTO`, `SEMANTIC_SCHOLAR_API_KEY`, `GROQ_API_KEY`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_WATCH_REPO`, `ALERT_WORKSPACE_ID`, `WEBHOOK_URL`, `WEBHOOK_ALLOWED_HOST`).
