# Production deployment

Deploy the production bundle to Vercel and the Python API to Render. The browser connects directly to the Render origin over HTTPS, including for server-sent events. Keep one Render instance and one Uvicorn worker for the demo's process-local sessions and quotas.

## Render

Connect the Git repository and create a Blueprint using the root `render.yaml`. Its build command installs the root `requirements.txt`. Its start command binds to `0.0.0.0:$PORT` and uses `/api/v1/ready` as the health check. Render supports these fields in its Blueprint and native FastAPI setup. [Blueprint reference](https://render.com/docs/blueprint-spec), [FastAPI on Render](https://render.com/docs/deploy-fastapi), [Render health checks](https://render.com/docs/health-checks).

Set these values in the Render service environment.

| Variable | Value |
| --- | --- |
| `GHOSTPROCESS_LLM_API_KEY` | Provider key, stored only on Render |
| `GHOSTPROCESS_LLM_MODEL` | Exact chat-completions model ID supported by the provider |
| `GHOSTPROCESS_CORS_ORIGINS` | JSON array of the exact Vercel production origin and any explicitly trusted preview origins |
| `GHOSTPROCESS_LLM_BASE_URL` | Optional OpenAI-compatible HTTPS base URL |
| `GHOSTPROCESS_DEMO_ACCESS_CODE` | Optional shared invite code for judges, stored only on Render |

The Blueprint sets the model provider to OpenAI-compatible and requires usable provider configuration for readiness. Liveness reports whether the process responds. Readiness also checks the base database connection and required configuration. A real inference and recovery in the hosted smoke test verifies the provider and its model.

The start command is also available for a manual Render service.

```sh
python -m pip install -r requirements.txt
python -m uvicorn app.main:create_app --app-dir backend --factory --host 0.0.0.0 --port "$PORT" --workers 1 --no-proxy-headers --limit-concurrency 64 --timeout-graceful-shutdown 60
```

### Demo data and controls

Public session creation issues a short-lived bearer token. Every workflow, recovery, approval, activity stream, and report is scoped to that token's isolated seeded database. The Chaos Lab reset restores one environment inside the current session. A reset preserves the session's quotas.

The free Blueprint deliberately uses temporary SQLite storage. Each demo session has its own SQLite file and expires after one hour. Process restarts, spin-downs, and redeploys clear active demo sessions, so download wanted reports before leaving. `GHOSTPROCESS_DATABASE_URL` configures the base database, which is separate from demo-session storage. For durable data in private mode, use a persistent SQLite path on a supported paid Render disk and set `GHOSTPROCESS_PUBLIC_DEMO=false`. Render free services provide an ephemeral filesystem and may sleep when idle. [Render free instance limits](https://render.com/docs/free), [Persistent disks](https://render.com/docs/disks).

The Blueprint sets per-session request, mutation, run, and activity-stream quotas, a deployment-wide run budget, and bounded recovery tool calls, iterations, retries, and deadline. API request limits use the trusted transport peer and a deployment-wide window. Render peers can be shared across visitors. Session quotas are separate, and the API ignores client-supplied forwarded IP headers. Set an invite code for a restricted judging event. Rate-limit counters are process-local and start fresh on restart.

## Vercel

Import the same repository and set **Root Directory** to `frontend`. The checked-in configuration uses Vite, `npm ci`, `npm run build`, and the `dist` output. It rewrites client-side routes to the SPA and adds framing and referrer protections. Set `VITE_API_BASE_URL` to the bare Render HTTPS origin, then redeploy after a change. Only that public origin is exposed by the Vite build configuration. [Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite), [Vercel configuration](https://vercel.com/docs/project-configuration/vercel-json).

Keep provider credentials and optional invite codes out of Vercel variables, source files, and the Git index. Only publish the tracked project files. The ignore rules exclude local environment overrides, credentials files, SQLite files, local platform links, and browser-test outputs.

## Hosted verification

Once both public URLs are available, install the frontend dependencies and Playwright Chromium, then run the hosted test from `frontend/`. Set `GHOSTPROCESS_HOSTED_FRONTEND_URL` and `GHOSTPROCESS_HOSTED_BACKEND_URL` to the deployment origins. If enabled, supply the invite code through `GHOSTPROCESS_HOSTED_DEMO_ACCESS_CODE` in the test process.

```sh
npm ci
npx playwright install chromium
npx playwright test hosted.spec.ts
```

The test checks both health endpoints, Vercel page loading and connectivity, scoped failure injection, a real agent investigation, approval, execution, independent verification, an actual report download, and a mobile viewport. The test fails if the hosted agent escalates or fails to verify this case. Its actions run in a newly created demo session.
