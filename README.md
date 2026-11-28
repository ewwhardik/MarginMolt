# MarginMolt

[Open the live citation observatory](https://marginmolt.niktan.workers.dev/) · [Watch the operator demo](https://github.com/adimataprabhata/MarginMolt/raw/refs/heads/main/traces/operator-demo.mp4)

[Model evaluation, researcher-role walkthrough and operational audit](AUDIT.md)

## Use the hosted agent

Choose **Run live demo** to check a real retracted paper in a separate sample workspace. For your own Markdown, choose **Check my notebook**, paste or import the text, and select **Run notebook**. Open **Evidence** to inspect each passage, visit the paper and retraction notice, and mark a review complete. Enable **Scheduled monitoring** to check the saved notebook after one minute and then hourly for 48 hours, including while the browser is closed. Successful scans preserve review decisions for matching evidence.

**Kill switch** latches the workspace, revokes the current run, clears its schedule and discards staged findings. Re-arm explicitly to permit another run. The audit view exports machine-readable evidence. A real stop was acknowledged in 199 ms on one test connection; latency varies. [Deployed stop receipt](traces/hosted-stop.json)

The public service uses a browser-scoped workspace cookie. Use the example or non-confidential notes. Losing the cookie loses access to that workspace. Hosted inputs are stored on Cloudflare, with matched passages sent to Workers AI. Shared daily budgets are 240 scans and 160 inference calls. This release has no organizational accounts, deletion UI, backup recovery guarantee or independently verified service level. For confidential material use local inference and recorded metadata.

A paper in your research notebook was retracted. MarginMolt checks which passages rely on it, records review tasks with the original excerpts and links each one to its retraction notice. Historical mentions appear separately in the reading copy. The source notebook stays in the researcher's hands.

## Try the example

Use Python 3.11 or newer in a virtual environment. From a clone:

```sh
python -m pip install .
marginmolt prepare
marginmolt scan examples/notebook
marginmolt review
marginmolt scan examples/notebook
```

The first scan checks live Crossref metadata for a real social-science retraction. The notebook contains original illustrative prose. On the tested local model run, two passages enter the queue, one is recorded as historical, and a title-only mention creates no finding. The second scan reports zero changes. Each review entry identifies the file, line, passage, paper and notice. Use `marginmolt review > review.txt` to export a reading copy outside the notebook.

The local model downloads about 28 MB once. To demonstrate the same tool actions with recorded metadata after preparing the model, add `--snapshot examples/crossref.json` to the scan. Local inference needs no paid key. The example snapshot contains only the two relevant works; use live lookup for your own notebook.

## Workers AI

Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in your shell. The Workers AI token template is documented in the [Cloudflare REST guide](https://developers.cloudflare.com/workers-ai/get-started/rest-api/). Selecting this mode sends matching paragraph text to Cloudflare and uses your account quota.

```sh
marginmolt scan examples/notebook --model cloudflare
marginmolt review
```

## Leave it running

On the configured Windows development machine, run `./scripts/run-cloud.ps1` from the repository to use the current user's encrypted credential and display the resulting queue. The [live cloud trace](traces/cloudflare-live.jsonl) shows the initial scan and a replay.

```sh
marginmolt watch examples/notebook --interval 3600
```

Runs emit JSON events to stdout and append them to `.marginmolt/trace.jsonl`. Place an empty file named `STOP` in the state directory to stop at a checkpoint. Remove it and rerun to resume. Each notebook needs its own private `--state` directory outside the notebook. The state contains verbatim research excerpts. A failed run leaves the previous queue available. Watch exits after an unrecoverable error and reports the cause.

## Verify

```sh
python -m unittest discover -s tests
python tests/run_traps.py
```

The [research and plan](PLAN.md), [agent design](AGENT.md), [safety limits](SAFETY.md), [two live scan traces](traces/demo.jsonl), and [official Trap Pack results](tests/trap-results.json) accompany the implementation.

## Deploy the web service

From the repository, change into `web/`, then run `npx wrangler deploy` with a Cloudflare account authorized for Workers, Durable Objects and Workers AI. The build embeds the optimized optical illustration, field guide, progress display and notebook client into the Worker bundle.
