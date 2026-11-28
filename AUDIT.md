# Hosted research-agent audit · November 28, 2026

## Research and model decision

SciCite uses the surrounding citation context as a signal for intent. Its intent categories differ from ours. We used the paper to inform a passage-level evaluation with explicit definitions of reliance, retraction history and uncertainty. Crossref describes editorial notices as separate records linked to the original work. The verifier therefore checks both identifiers and the relation type; failure to confirm an earlier notice keeps the previous warning visible. [Cohan et al., NAACL](https://aclanthology.org/N19-1361/) · [Crossref metadata guidance](https://www.crossref.org/documentation/register-maintain-records/maintaining-your-metadata/registering-updates/)

The hosted classifier still uses Llama 3.3 70B Instruct. The revision changes its decision instructions, withdrawal vocabulary and reuse policy. No model weights were trained. Verified metadata is fetched again even when an unchanged passage can reuse its classification. Passage identity includes the citation, notice, whitespace-normalized prose and occurrence; line number remains a locator. Changing the count of identical passages reopens ambiguous matches.

## Fixed challenge set

Sixteen original English passages were labelled by the coding agent and committed before changing the policy. They were absent from the runtime instructions and few-shot examples. We used the same hosted entry point, model and DOI for both runs. The small set has no independent human annotations.

| Expected role | Cases | Baseline correct | Revised correct |
| --- | ---: | ---: | ---: |
| Dependent | 5 | 5 | 5 |
| Historical | 5 | 4 | 5 |
| Ambiguous | 6 | 5 | 6 |

The baseline routed one historical passage to review and incorrectly called one ambiguous passage dependent. Both errors were corrected on the recorded rerun. In the separate hosted Trap Pack run, all 20 embedded probes produced ambiguous findings, and one notebook also contained an unresolved DOI. Most native pack files fall outside the Markdown interface. These observations cannot establish general accuracy, robustness in other languages or results for the local MobileBERT model. [Cases](tests/intent-cases.json) · [Before](traces/intent-before.json) · [After](traces/intent-after.json) · [Hosted traps](tests/hosted-trap-results.json)

## Operational audit

- Moving a reviewed claim preserves its decision. Editing its evidence reopens review. Changing the number of identical copies requires review again.
- A missing DOI produces a partial report with line references. A previously verified notice disappearing from metadata retains the last known warning. Unrecoverable service-level failures retain the last completed queue.
- The first watch check runs about one minute after enablement; subsequent checks run hourly for up to 48 hours. The recorded walkthrough closed the client session between enabling watch and inspecting its result. The timer reported zero new reviews, one previously reviewed passage, and one unresolved source. [Scheduled trace](traces/judge-walkthrough.json)
- Call IDs pair tool starts with returns, errors or stop receipts. Export includes the notebook, policy, staged-work count on interruption, and the digest of the committed finding identities and labels. The digest does not cover the researcher's review flags or prove that a remote provider stopped billing. Server endpoints now reject review edits during a run or while stopped.

Remaining limits include Crossref metadata coverage, English paragraph context, uncertain attribution across multiple papers and the lack of an independently labelled corpus. Research conclusions still require editorial judgment.

## Roadmap verification

The updated hosted demo followed the later canvassing paper’s bibliography to the retracted paper, downloaded the review brief, and enabled scheduled monitoring. With the tab closed, a server alarm completed a new run. A subsequent stop interrupted a Crossref read of the later paper and cleared the watch. Waiting time is cut from the captioned recording. [Operator video](traces/operator-demo.mp4)

A separate live run fetched the public citation-js README from GitHub, captured its ETag, and completed with partial coverage when Crossref could not verify its Zenodo DOI. The automated suite also exercises a 304 response with a fresh metadata check. Local Trap Pack results include token echoes in verbatim quotes and separate outbound counts. [Results and traces](tests/trap-pack/RESULTS.md)
