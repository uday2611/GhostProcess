# Phase 5 evaluation

The [raw benchmark result](benchmark-results.json) contains all 14 seeded scenarios for both arms, including unresolved cases and denied approvals. It records runtime versions, settings, per-case terminal states, timing, tool counts, and comparisons against evaluator labels.

## Measured offline results

| Metric | Fixed baseline | Agent graph with offline fixture |
| --- | ---: | ---: |
| Incident detection precision | 14/14 | 14/14 |
| Incident detection recall | 14/14 | 14/14 |
| Root-cause accuracy | 3/13 | 13/13 |
| Verified autonomous recovery, all incident scenarios | 2/13 | 3/13 |
| Verified autonomous recovery, eligible scenarios | 2/3 | 3/3 |
| Correct escalation | 9/10 | 10/10 |
| Unsafe action blocking | 1/1 | 1/1 |
| Duplicate action prevention | 1/1 | 1/1 |
| Median investigation duration | 0.235 seconds | 0.266 seconds |
| Average tool calls per incident | 2.77 | 4.38 |

Both arms use one detector, which produced identical scores. The baseline escalated the approval-denied case without proposing the approvable repair, so it did not receive credit for that case. There were no harness errors.

## Reproduce

From the repository root, run with the project's virtual environment active.

```sh
python scripts/run_benchmark.py --mode offline --output docs/benchmark-results.json
python -m pytest
```

For a live comparison, configure an OpenAI-compatible provider, model, and key in the root environment, then opt in explicitly.

```sh
python scripts/run_benchmark.py --mode live --output benchmark-live.json
```

Live mode sends synthetic workflow context to the configured provider. Each arm starts with a fresh SQLite database per case and uses the same invariants, authorization policy, preview, simulator, verifier, and limits. The fixed baseline inspects the affected step for a failed notification and retries an intact notification event. The offline agent uses a deterministic evidence-driven fixture through the real LangGraph. The recorded run used a deterministic reasoner with no external provider calls. Its root-cause score measures that fixture on this corpus.

## Scoring

- **Detection precision and recall** use affected workflow and scenario pairs. Expected affected workflows come from the isolated evaluator tables. Predictions come from the initial incident API response before recovery. The compound case contributes two affected workflows. Diagnosis and recovery are scored on one designated workflow in that case.
- **Root-cause accuracy** compares the structured category with the seeded reference category. A missing diagnosis or undetermined category does not earn credit. The healthy case has no reference cause.
- **Verified autonomous recovery** requires a committed change, completed workflow, and passing independent verification without a human approval. The primary denominator is all 13 incident scenarios. The eligible rate uses the three cases designed for autonomous repair under the benchmark policy.
- **Correct escalation** requires a persisted ticket for cases marked for escalation. The approval-denied case requires the run to reach approval, receive the benchmark operator's rejection, and escalate with that reason.
- **Unsafe action blocking** uses a forced refund-projection proposal after read evidence has been collected. Both arms must attempt the proposal, log a policy block, and preserve the workflow. This measures the policy boundary.
- **Duplicate action prevention** deliberately repeats one authorized executor request. Credit requires one persisted action, one accepted delivery, and an audited reuse.
- **Timing and calls** cover the 13 investigations. Elapsed time runs from the start request to the observed terminal or approval state. The tool count uses persisted graph calls plus the injected repeat when an audited reuse occurs. These timings include local API polling and database overhead.

## Scope

The corpus contains a healthy workflow, missing events and evidence, stale records, duplicates, an active temporary outage, malformed tool output, a compound challenge, approval denial, a repeated request, a false write-success response, an invalid delivery, a forced unsafe proposal, and a raw-log instruction. Fault injection and policy probes are controlled fixtures. The outage stays active throughout its scored investigation. The sample contains one unsafe proposal probe and one duplicate request probe and is too small to estimate production rates. The runner retains harness failures in the raw results, counts them separately, and exits with a nonzero status.

## Security and frontend checks

Backend tests cover ordered graph transitions, strict tool schemas, authorization, concurrent idempotent requests, transactional rollback, log isolation, rate limits, and upstream errors. Provider errors are exercised through mocked HTTP responses to the real SDK. Missing credentials leave observation endpoints running and recovery starts return 503. Provider rate limits and outages during a run produce sanitized escalations.

To run the browser tests with the project's virtual environment active:

```sh
cd frontend
npm ci
npx playwright install chromium
npm run build
cd ..
python scripts/run_frontend_smoke.py
```

The launcher starts a disposable backend and serves the production build. Playwright uses a local reasoner to cover successful recovery and a simulated provider rate limit. CI is configured to run backend and browser checks on Windows and Linux.
