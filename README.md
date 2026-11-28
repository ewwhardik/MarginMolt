# MarginMolt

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
