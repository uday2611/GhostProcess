# Phase 7 submission report

Updated 27 December 2026. [Live application](https://ghostprocess-ai.onrender.com/) · [Demo video](https://cdn.jsdelivr.net/gh/uday2611/GhostProcess@2c61127/frontend/public/assets/GhostProcess-AI-Submission.mp4) · [Source](https://github.com/uday2611/GhostProcess)

## Completed features

- Three persistent simulations, scoped failure injection, invariant-based detection, and reproducible challenge mode
- LangGraph recovery loop with typed reads, structured diagnosis and plans, and an OpenAI-compatible provider adapter
- Counterfactual preview, exact-plan approval, scoped execution, idempotency, independent verification, and escalation
- React operations console with activity streaming, recovery memory, case replay, reports, and isolated public demo sessions
- [Submission README](../README.md), [judge walkthrough](judge-quickstart.md), and [2:55 demo script](demo-script.md). This phase did not add major application features.

## Test results

| Check | Outcome |
| --- | --- |
| Backend pytest suite | 46 passed, 1 skipped in 30.62 s. The separate live-provider test requires an opted-in, configured provider. |
| Frontend production build | Passed TypeScript checking and Vite bundling. |
| Local browser console and public demo | 3 passed. Console tests covered approval, verified recovery, report export, and mobile provider-rate-limit escalation. The public-demo test covered isolation and approved recovery in 6.2 s of automated test time. |
| Offline benchmark | All 14 scenarios completed in each arm and the recorded scoring counts reproduced. Zero harness errors. |
| Hosted checks | The automated hosted test was skipped in the original suite. The browser checks on 27 December are listed below. |

## Benchmark results

| Metric | Fixed baseline | Agent graph with deterministic fixture |
| --- | --- | --- |
| Detection precision and recall | 14/14 each | 14/14 each |
| Root-cause accuracy | 3/13 | 13/13 |
| Verified autonomous recovery across all incidents | 2/13 | 3/13 |
| Verified autonomous recovery for eligible cases | 2/3 | 3/3 |
| Correct escalation | 9/10 | 10/10 |
| Unsafe proposal blocking / duplicate prevention | 1/1 each | 1/1 each |
| Median investigation time in the fresh run | 0.297 s | 0.359 s |
| Average tool calls per investigation | 2.77 | 4.38 |

This is a small offline benchmark with a deterministic reasoner and a fixed retry baseline. The recovery denominator excludes the healthy case. Median time measures the harness, not judge time or live model latency. [Method and scope](evaluation.md)

## Submission audit

| Area | Finding |
| --- | --- |
| Exposed secrets | Pattern scan of source and submission files found no recognizable provider or Git tokens, cloud keys, or private-key blocks. Local environment files, databases, and generated test output are ignored. This was a pattern-based review. |
| Links | Repository-relative Markdown targets resolve. Render and Vercel references opened successfully. Localhost links require the documented local servers. The README now links to the application and video. |
| Unfinished core features | Reviewed the recovery path against the source and tests. The simulation, approval, execution, verification, and reporting paths are present. The hosted model escalated both recorded attempts. |
| Claims | README identifies the system as a simulator, scopes autonomy to policy-approved actions, and attributes benchmark scores to the fixture. |
| Demo stability | The fixed Education missing-record scenario is the primary walkthrough. Random challenges may escalate by design. The guide provides a warmed local fixture, a pass condition, and a fallback if hosted inference stalls. |

## Deployment verification

On 27 December the Render homepage returned HTTP 200 and the readiness endpoint reported ready. Two hosted Education investigations with a missing downstream record ended in escalation for insufficient evidence. The second report recorded five model-selected reads and no repair. The video shows this hosted outcome and a separate offline run that reached approval, verification and report download. A successful hosted repair remains unverified.

## Known limitations

- All observed services and writes are synthetic. No external business workflow is connected.
- These two hosted attempts are insufficient to estimate reliability or latency. The 60-second target assumes a prepared local rehearsal and excludes setup.
- The demo uses one worker, and hosted temporary sessions and in-process quotas reset on restart.
- Benchmark results describe 14 seeded cases. Safety probes use a single case for each reported blocking or idempotency measure.

## Remaining submission tasks

1. Submit the public project, application and video links on Unstop before the deadline.
2. Investigate the hosted escalations before claiming a verified repair with live inference.
