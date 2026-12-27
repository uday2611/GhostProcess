# GhostProcess AI

**Find the missing step. Verify the recovery.**

## Watch the demo

[![Play the GhostProcess AI demo showing a missing student record, agent investigation and verified recovery](docs/demo-preview.jpg)](https://cdn.jsdelivr.net/gh/uday2611/GhostProcess@2c61127/frontend/public/assets/GhostProcess-AI-Submission.mp4)

**[Watch the video · 2:59](https://cdn.jsdelivr.net/gh/uday2611/GhostProcess@2c61127/frontend/public/assets/GhostProcess-AI-Submission.mp4)** · [Download the MP4 from GitHub](https://raw.githubusercontent.com/uday2611/GhostProcess/main/frontend/public/assets/GhostProcess-AI-Submission.mp4) · [Open the live app](https://ghostprocess-ai.onrender.com/) · [Public source code](https://github.com/uday2611/GhostProcess)

A tuition payment goes through, but the campus system has no matching record. The video follows two separate runs using synthetic data.

| Time | What to watch |
| --- | --- |
| 0:00 | See how a successful payment can leave a student waiting for a receipt. |
| 0:37 | Inject a missing record in Chaos Lab and start the hosted investigation. |
| 1:04 | See the five tools the hosted model selected. The agent escalates the case without making a change. |
| 1:31 | Follow the same scenario in a separate offline run with a deterministic reasoner. |
| 2:06 | Review the three affected records, approve the plan and check independent verification. |
| 2:28 | Inspect the case report and the final dashboard. |

**Try it yourself.** Open the [Education scenario](https://ghostprocess-ai.onrender.com/chaos-lab?environment=education) and follow the [judge walkthrough](docs/judge-quickstart.md). Allow time for Render to wake up. The hosted model can escalate. The walkthrough includes a reproducible offline path for the approval and repair steps.

[Submission report](docs/submission-report.md) · [Deployment guide](docs/deployment.md)

## The overlooked problem

A payment can succeed while its receipt never reaches the student. An assessment can finish while the hiring system keeps the candidate waiting. The upstream service reports success and the downstream team sees a stuck case. Someone still has to trace the deliveries, locate the break, decide what is safe to retry, and prove the workflow recovered.

## The solution

GhostProcess AI is a recovery console for three synthetic cross-service workflows. It detects inconsistencies in persisted events and downstream records, gathers evidence, previews a proposed repair, and checks the resulting state independently. Operators can review the run, replay recorded activity, and download a case report.

## Why it is an autonomous agent

The operator starts a run against a detected incident. Within that scope, a configured LLM selects successive typed reads based on prior results, proposes an evidence-backed diagnosis, and plans a repair. LangGraph coordinates the loop and can proceed through permitted execution and verification without operator guidance between steps. Sensitive or wider changes pause for explicit approval. A missing precondition, failed verification, or exhausted budget can lead to escalation.

## When an investigation escalates

An **Escalated** run has stopped for review. For example, missing delivery IDs can prevent the agent from identifying the right record to change. Finish or cancel any active run on that workflow before using either control.

- In **Investigations**, choose **Close incident**, enter a reason and confirm. This removes that incident from the open queue and leaves the simulated records unchanged. The original run keeps its outcome.
- To try a new failure, choose **Reset workflow** in **Investigations**, **Workflows** or **Chaos Lab**. Check the workflow reference before confirming. This restores that sample, clears its current incidents, events and injected failures, and removes it from any challenge. Other workflows keep their data.

Both actions appear under **History → Operator actions**. Reports and operator history survive an individual reset within the session. Neither action counts as a verified recovery. Demo history expires with the temporary session.

## Architecture

```mermaid
flowchart LR
    UI["React operations console"] --> API["FastAPI API"]
    API --> SIM["Workflow simulator and invariant detector"]
    API --> AGENT["LangGraph recovery coordinator"]
    AGENT <-->|"Structured decisions and scoped evidence"| LLM["OpenAI-compatible model"]
    AGENT --> TOOLS["Typed local tools"]
    TOOLS --> POLICY["Preview, authorization, execution"]
    POLICY --> DB[("SQLite events, projections and audit")]
    SIM --> DB
    DB --> VERIFY["Independent invariant verification"]
    VERIFY --> AGENT
    AGENT -->|"Run status and activity stream"| UI
```

### Agent lifecycle

1. **Observe.** The detector correlates a stalled or inconsistent workflow with recorded events.
2. **Investigate.** The agent selects scoped reads, such as event history, service state, or downstream projections.
3. **Diagnose and plan.** Structured outputs cite observed evidence. A sandbox preview estimates projection changes and the affected dependencies.
4. **Authorize and act.** The policy allows a narrowly scoped repair, requests exact-plan approval, or blocks the proposal. The executor checks current preconditions and idempotency inside the write transaction.
5. **Verify or escalate.** A separate transaction reads persisted outcomes and reruns the invariants. The run records verified recovery or the reason it needs review.

### Workflow environments

| Environment | Example workflow |
| --- | --- |
| Education | Enrollment, payment, downstream ERP update, receipt, confirmation |
| E-commerce | Order and cancellation, refund projection, customer notification |
| Recruitment | Application, assessment, downstream ATS update, candidate notification |

### LLM tool integration

The backend uses the OpenAI Python SDK with an OpenAI-compatible provider. The model returns validated structured choices, diagnoses, and plans. The application dispatches typed tools from a local registry for scoped reads, authorized simulation repairs, and escalation. Tools can inspect delivery history and projections or replay a supported event. The model sees scoped, redacted synthetic evidence and has no access to evaluator labels. The local browser rehearsal and offline benchmark use a deterministic reasoner through the same graph.

### Core features

- Command Center and Workflows with persisted incidents, event history, and service projections
- Chaos Lab with reproducible fault injection and seeded challenge mode
- Investigations with streaming activity, evidence, plans, and before-and-after previews
- Approvals, verification results, escalation, and recovery insights
- Audit history, case replay, report download, and isolated public-demo sessions

### Safety and authorization

Operator mutations require an authorized bearer token or scoped demo session. The registry validates inputs and permitted actions. Sensitive repairs and actions above the configured blast-radius limit need explicit approval bound to the exact proposal. Execution checks for stale state and duplicate requests. Payment, order, and refund transitions have no recovery write permission. Tool, retry, and time limits bound the run. Public sessions have expiry and quotas. [Architecture and controls](docs/architecture.md)

## Install and run

Requires Python 3.12 and Node.js 22.12 or newer. From the repository root on Windows PowerShell:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --app-dir backend --factory --reload
```

In a second terminal:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open the [local console](http://localhost:5173) or [API docs](http://127.0.0.1:8000/docs). On macOS/Linux, use `python3.12 -m venv .venv`, `.venv/bin/python`, and `npm`. For live local recovery, set the operator token and LLM settings, restart the backend, and connect via **Operator access**. The [judge walkthrough](docs/judge-quickstart.md) has a credential-free rehearsal.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `GHOSTPROCESS_DATABASE_URL` | Database URL. Defaults to project-local SQLite. |
| `GHOSTPROCESS_CORS_ORIGINS` | JSON array of trusted frontend origins. |
| `GHOSTPROCESS_SIMULATION_TOKEN` | Private local operator token for controls. |
| `GHOSTPROCESS_SIMULATION_INVARIANTS` | Optional JSON override for detection rules. |
| `GHOSTPROCESS_LLM_PROVIDER` | `disabled` by default. Use `openai` for live inference. |
| `GHOSTPROCESS_LLM_MODEL`, `GHOSTPROCESS_LLM_API_KEY` | Provider model ID and backend-only credential. |
| `GHOSTPROCESS_LLM_BASE_URL` | Optional OpenAI-compatible endpoint. |
| `GHOSTPROCESS_PUBLIC_DEMO`, `GHOSTPROCESS_REQUIRE_LLM` | Enable isolated public sessions and require provider configuration for readiness. |
| `GHOSTPROCESS_DEMO_ACCESS_CODE` | Optional backend-only invite code. |
| `GHOSTPROCESS_DEMO_*`, `GHOSTPROCESS_API_*`, `GHOSTPROCESS_RECOVERY_*` | Session storage, expiry, quotas, request limits, and recovery budgets. |
| `VITE_API_BASE_URL` | Public API origin for the frontend build. Leave empty for the usual local proxy. |
| `DEV_API_TARGET` | Optional Vite development proxy target override. |

See [.env.example](.env.example) for defaults. Keep credentials out of `VITE_*` variables and Git.

### Test commands

From the repository root with the virtual environment active, run `python -m pytest`, `python scripts/check_health.py` against a running local server, and `python scripts/run_benchmark.py --mode offline`. From `frontend`, run `npm run build` and `npx playwright install chromium`. Then run both `python scripts/run_frontend_smoke.py` and `python scripts/run_frontend_smoke.py --public-demo` from the root. In Windows PowerShell, use `npm.cmd` and `npx.cmd` if necessary.

The hosted smoke test is `npx playwright test hosted.spec.ts` from `frontend`, with both HTTPS origins configured as described in the [deployment guide](docs/deployment.md). The separate live backend test requires a configured provider and explicit `GHOSTPROCESS_RUN_LIVE_SMOKE=1`.

## Measured benchmark

14 seeded offline scenarios, including one healthy workflow. The baseline and fixture-driven agent share the same detector, policy, simulator, and verifier.

| Metric | Fixed baseline | Agent graph with offline fixture |
| --- | ---: | ---: |
| Incident detection precision / recall | 14/14 each | 14/14 each |
| Root-cause accuracy | 3/13 | 13/13 |
| Verified autonomous recovery, all incidents | 2/13 | 3/13 |
| Verified autonomous recovery, eligible cases | 2/3 | 3/3 |
| Correct escalation | 9/10 | 10/10 |
| Unsafe action blocking | 1/1 | 1/1 |
| Duplicate action prevention | 1/1 | 1/1 |

These figures describe the seeded offline corpus and deterministic reasoner. They do not measure a live model or production performance. See the [scoring details](docs/evaluation.md) and [recorded raw results](docs/benchmark-results.json).

## Simulation disclosure, limitations, and roadmap

All workflows, incidents, and effects are simulated. No real payment, enrollment, order, or candidate system is connected. Live inference sends scoped synthetic evidence to the configured provider. The demo runs with one worker and SQLite. Temporary hosted sessions can disappear on restart, provider latency can vary, and the benchmark is small. Future work includes a larger live-model evaluation, durable multi-worker operation, and carefully scoped integrations with staging systems.

## Third-party attributions

The backend uses FastAPI, Uvicorn, SQLAlchemy, SQLite, Pydantic Settings, LangGraph, and the OpenAI Python SDK. The frontend uses React, React Router, Vite, TypeScript, Tailwind CSS, Three.js (MIT) for the interactive 3D models, and Lucide icons. Inter by Rasmus Andersson, Newsreader by the Newsreader Project Authors, and JetBrains Mono by JetBrains are distributed through Fontsource under the SIL Open Font License. Tests use pytest and Playwright. See the [backend requirements](backend/requirements.txt) and [frontend dependency manifest](frontend/package.json) for declarations. Third-party packages retain their respective licenses.
# GhostProcess
