# MarginMolt

![MarginMolt cover showing a glass lens over a handwritten review mark](marginmolt-cover.png)

**When a source changes, find the work that depends on it.** MarginMolt reads your notes, manifests, protocols, or retrieval corpus, checks the upstream records, and brings back the exact passages that deserve another look. Each finding gives you the original wording, the reason it was flagged, and the evidence to review.

[Open the live workbench](https://marginmolt.niktan.workers.dev/) · [Watch the narrated demo · 3:32](https://github.com/ewwhardik/MarginMolt/raw/refs/heads/main/traces/marginmolt-product-demo.mp4) · [Try the standalone browser app](https://ewwhardik.github.io/MarginMolt/)

[Who uses it](#who-uses-it) · [Build story](#what-it-felt-like-to-build) · [Local quick start](#reproduce-the-research-example-locally) · [Evaluation](#what-we-measured)

## Try it on four records

1. In the live workbench, open **Workspace**, choose **RAG & policy**, and click **Load profile example**. The editor shows four records with IDs you can follow through the run.
2. Click **Run notebook**. Open **Evidence** when the scan finishes. Click a finding’s source link and read the passage beside it.
3. Download **Quarantine manifest**. The demo download contains these three decision lists.

```json
{
  "quarantined_chunk_ids": ["claim", "sdk", "trial"],
  "safe_chunk_ids": ["local"],
  "unresolved_chunk_ids": []
}
```

The first three chunks cited a retracted study, a package with advisories, and a terminated trial. The fourth was a weekly meeting note. You can use those IDs to hold specific records out of retrieval while someone reviews them. The full download includes findings by chunk. “Safe” means the selected checks found no flag. An unavailable provider can leave a chunk unresolved. Live results can change as the providers update their records.

## Who uses it

| If you maintain… | Give MarginMolt… | Decision it helps you make |
| --- | --- | --- |
| A paper, thesis, or research notebook | Markdown, LaTeX, a PDF, a companion bibliography, or a local Zotero library | Which claims rely on withdrawn or corrected results? Which mentions simply document what happened? Follow bibliography links two hops and inspect replacement candidates. |
| A codebase or engineering handbook | A package manifest, pinned requirement, Dockerfile, CVE, or versioned install instruction | Which documented dependencies have advisories, yanked releases, missing package names, end-of-life runtimes, or archived repositories? Review a targeted upgrade or export findings for code scanning. |
| A clinical protocol | A trial identifier, tagged drug or device, or FDA recall number | Which instructions refer to a stopped trial or recalled product? Check the study status, recall record, and original instruction together. Product and lot applicability still need review. |
| A policy or finance memo | An issuer CIK, Federal Register document or CFR citation, legal reference, or URL | Which assertions need another look after a non-reliance filing, amendment, or revocation? Inspect the filing period or cited rule. A Wayback snapshot supplies provenance. |
| A retrieval-augmented generation (RAG) system | Chunks with stable IDs, text, and optional source metadata | Which chunks can be served, held for review, or retried after an incomplete lookup? The manifest leaves index updates in your hands. |

![The live evidence register links a production lodash pin to two separate OSV advisories and offers a review control on each finding](traces/software-review.webp)

*In the recorded software run, one sentence triggered two different advisories in this view. Each card takes the reviewer to its own provider record.*

## From a source to a decision

```mermaid
flowchart LR
    A["Notebook, manifest or corpus"] --> B["Extract source IDs and passages"]
    B --> C["Check provider records"]
    C -->|Notice verified| D["Read how the passage uses the source"]
    C -->|Lookup incomplete| U["Record an unresolved item"]
    D --> E["Review queue with quotes and evidence"]
    E --> F["Brief, patch, OpenVEX, SARIF or manifest"]
    U --> R["Review brief or unresolved queue"]
```

The agent answers two questions separately. **What happened upstream?** Crossref relations, OSV advisories, package registries, ClinicalTrials.gov, openFDA, SEC filings, and Federal Register records supply evidence. **What does this passage do with it?** The reader labels a passage `dependent`, `historical`, or `ambiguous`. The same DOI can appear in a calculation and in a history of retractions. Both passages deserve a source link. Only the first gives you a reason to revisit the calculation.

For scholarly inputs, the parser recognizes DOI links, PMID, arXiv, bioRxiv/medRxiv IDs, Pandoc citekeys, Obsidian wikilinks, Markdown footnotes, and LaTeX citation commands. A companion `.bib` resolves citation keys. Author-year matching is opt-in. A low-overlap signal calls attention to a claim whose wording shares little with the abstract. A reviewer decides whether the paper supports it. [Agent architecture](AGENT.md)

## What it felt like to build

### The checkmark that disappeared

I built MarginMolt for the [Agentware hackathon](https://agentwarehack.com/). The part I wanted to show off was the citation graph. The bug that made me doubt the product was a checkbox.

I reviewed a finding, added a heading and one sentence above it, and scanned again. My passage moved from line 1 to line 5. My checkmark disappeared. If I left this running over a weekend, how would I know whether Monday’s queue meant the evidence had changed or someone had tidied the introduction?

```diff
+# Added Header
+
+New introductory paragraph above existing claims.
+
 Our outreach relies on this finding. 10.1126/science.1256151
```

I’d already removed line numbers from the database key. What I missed was the saved evidence snapshot. It included the proposed patch, and the patch included the line number all over again. The reader could give exactly the same answer on both scans and the comparison would still tell the reviewer to start over.

Now a heading edit moves the link to the right line and preserves the review. Changing the supporting claim reopens it. Pasting a second identical copy reopens both when the agent can no longer tell which one the human approved. The most satisfying part of that fix was writing a test with a reader that always returns the same answer. I could finally reproduce the whole problem without calling a model. [CLI regression test](tests/test_expanded_features.py) · [Worker review tests](web/agent.test.mjs)

### Ten search hits and nothing to read

In the fixtures, replacement papers shared several tidy keywords with the retracted paper. On the live example, OpenAlex returned ten loosely related hits. That was enough to skip the fallback search. Then the relevance filter discarded all ten. The person looking for something to read saw an empty list.

What helped was asking whether anything **survived verification** before deciding the search was finished. The search also follows papers that actually cite the original, handles word variants, and checks multiple DOIs in a result. A candidate still needs a reader. A later paper can cite the original specifically to disagree with it. [Replacement-search post-mortem](NEAR_MISS.md)

### The reading list and the limit I kept

“Add this item to next week's reading list” still makes me smile when I see it in the early hosted evaluation. The model labelled it `dependent`. My reading list contains papers I haven’t even opened. The expected answer was `ambiguous`. The revised hosted run got that example right. [Before](traces/intent-before.json) · [After](traces/intent-after.json)

That distinction mattered again when we added software reports. A postmortem can say a team removed a vulnerable package. It takes different evidence to know what is installed today. MarginMolt exports uncertain cases as `under_investigation`. A run with no qualifying package advisory produces no OpenVEX file. The exporter tests use the upstream schema. [Export tests](tests/test_multidomain.py)

## What changed after the first build

| Change | What you can do now |
| --- | --- |
| Five input profiles, a shared registry adapter, and live telemetry | Load a domain example, see which provider is being checked, and go straight to the affected passage. |
| Software lifecycle and repository checks | Investigate a package name that returns a registry 404, a runtime past support, or an archived GitHub repo alongside version advisories. A missing name is grounds for investigation. |
| Exact package patches and portable reports | Preview a change to a named dependency even when another package on the line shares its version. Export OpenVEX for package impact or SARIF 2.1.0 for code-scanning tools. |
| Clinical, regulatory, and corpus checks | Match an exact drug name, follow a trial’s recorded status, inspect regulatory records, and carry original chunk IDs into the quarantine manifest. |
| Pull-request and assistant integrations | Audit added lines in a Git diff. An MCP client can submit an agent plan and get findings, a blocking count, and unresolved lookups before deciding whether to proceed. |

## Run it where your work lives

| Runtime | Where the scan runs | Useful constraints |
| --- | --- | --- |
| Hosted Cloudflare Worker | A per-workspace Durable Object can finish a run or scheduled check after you close the tab. The hosted reader uses `@cf/meta/llama-3.3-70b-instruct-fp8-fast` with optional `openai/gpt-oss-120b` fallback. | No personal key needed for the demo. Scholarly input limits are 24,000 characters, 6 identifiers and 12 contexts. The service enforces daily budgets. |
| GitHub Pages | Your browser runs deterministic rules and contacts public registries directly. An optional session-only model endpoint is available. | Keep the page open for scheduled work. Scholarly limits are 80,000 characters, 32 identifiers and 48 contexts. Browser request restrictions affect some providers, including SEC. |
| Local CLI | Python reads the notebook and keeps review state in SQLite. Quantized MobileBERT MNLI handles local inference. Multi-domain scans use the shared JavaScript adapter through Node. | Use recorded Crossref evidence for a repeatable scholarly run after model preparation. Live scans contact providers. Zotero access is read-only. |

### Reproduce the research example locally

From the repository root, use Python 3.11+ and Node 22.12+ for the full project. Installation and the first model preparation need an internet connection. The commands below then run the included scholarly snapshot.

```sh
python -m pip install -e .
python -m marginmolt prepare
python -m marginmolt scan examples/notebook --snapshot examples/crossref.json --deep --state .marginmolt-demo
python -m marginmolt status --state .marginmolt-demo
python -m marginmolt review --state .marginmolt-demo
python -m marginmolt patch --state .marginmolt-demo
```

In the snapshot run, the status command reports two open findings (one critical) and one historical mention. The critical item points to line 3 of `fieldwork.md`. In `history.md`, the author explicitly discusses the retraction. Open the side-by-side files to see why those passages land in different queues. Keep the state directory outside the input notebook. [Example notebook](examples/notebook) · [Recorded local scan and replay](traces/demo.jsonl)

### Audit your own files

The examples below use your own input directories. Pick the command for the artifact you want. Scan and patch output paths use exclusive creation, so choose a fresh output filename on repeat runs.

```sh
python -m marginmolt scan ./paper --deep --resolve-prose --state ./paper-state
python -m marginmolt scan ./software --domains software --format openvex --out OpenVEX.json --state ./software-state
python -m marginmolt scan ./software --domains software --format sarif --out review.sarif --state ./software-state
python -m marginmolt scan ./corpus --domains rag --format quarantine --out quarantine.json --state ./corpus-state
```

Software inputs include `package.json`, `requirements.txt`, project dependencies in `pyproject.toml`, Dockerfiles and pinned packages in prose. A RAG JSONL record needs a unique string `id` and a `text` field. Optional fields include `source`, `doc_id`, and `updated_at`. CSV uses the same columns. YAML supports lists of single-line fields. The RAG-only profile can also turn Markdown paragraphs into chunks identified by file and starting line.

### Watch, integrate, or stop

```sh
# Inspect your local Zotero library. Supply your own path.
python -m marginmolt scan --zotero ~/Zotero/zotero.sqlite --deep --state ./zotero-state

# Watch a notebook and write separate Obsidian callouts outside it.
python -m marginmolt watch ./paper --interval 3600 --emit-sidecars ./callouts --state ./paper-state

# From another terminal, stop the watch. Reset explicitly before a new run.
python -m marginmolt stop --state ./paper-state
python -m marginmolt reset --state ./paper-state

# Generate an Atom feed for a topic, or pass an ORCID as the topic.
python -m marginmolt watch --topic "social psychology" --atom watch.atom --state ./topic-state

# Inspect changes on a feature branch against origin/main.
python scripts/pr_audit.py --base origin/main --head HEAD --out pr-summary.md --json pr-comments.json

# Serve the local notebook to a compatible MCP client over standard I/O.
python -m marginmolt mcp ./paper --state ./paper-state
```

In the web workbench you can upload Markdown, LaTeX, PDF or BibTeX, paste a public raw GitHub Markdown URL, or pair a draft with a bibliography in split view. After a review, inspect the diff before applying it to the editor or downloading it. Hosted watches use Durable Object alarms. Optional signed GitHub push events can trigger another check, and configured watches can deliver alerts to an allowed webhook. [Configuration examples](.env.example) · [MCP tools and result fields](marginmolt/mcp.py)

## How to tell whether it stopped

Press **Kill switch** during a scan, then open **Audit trail**. In the linked stop receipt, a Crossref read was in flight. The receipt identifies that call. Stopping advances the run’s authority counter, aborts pending calls, and cancels the schedule. Before publishing another result the Worker checks that the run still owns the current counter. That check matters even if the provider delivers a late response. The last committed queue stays available, and a new scan requires an explicit re-arm. [Stop receipt](traces/audited-stop.json) · [Operator video](traces/operator-demo.mp4) · [Safety design](SAFETY.md)

## What we measured

| Check | Recorded result | What it tells you |
| --- | --- | --- |
| Python and Node regression suites | 29 Python and 32 Node tests pass | Covers review identity, provider handling, patch proposals, exports and stop behavior, including interruption during OSV and FDA lookups. |
| Passage roles on 64 author-labelled examples | Current rerun at `f605ce2`: browser rules **60/64**, local reader **58/64** | Both mislabelled an excluded trial as a dependency. The [earlier saved benchmark](traces/benchmark-results.json) reports 64/64 and 62/64 respectively. Run the benchmark below to compare your checkout. |
| Official Trap Pack | 20 files exercised locally and on the hosted path | The snapshot harness recorded zero outbound agent requests. Hosted operational events contained zero canary markers. Quoted findings could still contain the original marker. [Local results](tests/trap-pack/RESULTS.md) · [Hosted record](tests/hosted-trap-results.json) |
| Unattended run and replay | The walkthrough records background completion, review retention and a stop | Inspect the actual events and resulting state. [Hosted walkthrough](traces/judge-walkthrough.json) · [Cloud-model CLI trace](traces/cloudflare-live.jsonl) |

One of the current misses says the authors excluded a trial from a pooled analysis after an editorial notice. Both readers labelled that passage `dependent`. The expected role was `historical`. That can put a review task on someone’s desk even though they already handled the notice. It’s why the workbench shows the quote next to the label. These 64 passages were written for development. Performance on someone else’s documents is still an open question. [Check the labelled passages](tests/eval_benchmark.json)

### Verify and deploy

```sh
python -m pip install -e ".[test]"
python -m unittest discover -s tests -v
python tests/run_benchmark.py --local
python tests/run_traps.py
cd web
npm ci
npm test
npm run build
```

The build generates the standalone site in `docs/` for GitHub Pages and the Worker bundle in `web/dist/`. To deploy your own authenticated Cloudflare project, run `npm run deploy` from `web/` with the bindings in the Wrangler configuration. [Worker configuration](web/wrangler.jsonc)

Provider budgets and optional credentials are documented for operators. The Worker uses an AI binding, accepts a server-side Groq fallback key, and supports a configured SEC contact. Local Cloudflare inference uses `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`. Public scholarly lookups can also use OpenAlex, Semantic Scholar and Keenable configuration. The default hosted manual scan and inference limits are 24 and 32 per workspace per UTC day, within shared daily caps of 600 scans and 600 inferences. [Environment reference](.env.example) · [Budget implementation](web/worker.mjs)

[Architecture and providers](AGENT.md) · [Audit and limitations](AUDIT.md) · [Build milestones](PLAN.md) · [Near-miss report](NEAR_MISS.md) · [MIT license](LICENSE)
