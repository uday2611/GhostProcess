# Production deployment

[Deploy GhostProcess to Render](https://render.com/deploy?repo=https://github.com/uday2611/GhostProcess) using the root `render.yaml` Blueprint. Review the free Docker web service and enter `GHOSTPROCESS_LLM_API_KEY` in Render's secret prompt. Use the AdaptionLabs key for the configured `glm-5.3-flash` model at `https://api.prod.adaptionlabs.ai/api/v1`. Never commit the key. Public visitors can consume inference credits. Set `GHOSTPROCESS_DEMO_ACCESS_CODE` in Render to restrict access to judges if desired.

## One service, one URL

The Dockerfile builds React with Node 22 and copies only the compiled frontend into the Python 3.12 runtime alongside the API. FastAPI serves the frontend at `/`, static files at `/assets` and the API at `/api/v1`. Leave `VITE_API_BASE_URL` unset. Keep one worker and one instance for session isolation. Render checks `/api/v1/ready` for provider configuration and database connectivity. Readiness does not test live inference.

After the first deploy, open the assigned Render URL, refresh `/chaos-lab`, and run the Education example. Use the verification steps below for the full test.

### Demo data and controls

Public session creation issues a short-lived bearer token. Every workflow, recovery, approval, activity stream, and report is scoped to that token's isolated seeded database. The Chaos Lab reset restores one environment inside the current session. A reset preserves the session's quotas.

The free Blueprint deliberately uses temporary SQLite storage. Each demo session has its own SQLite file and expires after one hour. Process restarts, spin-downs, and redeploys clear active demo sessions, so download wanted reports before leaving. `GHOSTPROCESS_DATABASE_URL` configures the base database, which is separate from demo-session storage. For durable data in private mode, use a persistent SQLite path on a supported paid Render disk and set `GHOSTPROCESS_PUBLIC_DEMO=false`. Render free services provide an ephemeral filesystem and may sleep when idle. [Render free instance limits](https://render.com/docs/free), [Persistent disks](https://render.com/docs/disks).

The Blueprint sets per-session request, mutation, run, and activity-stream quotas, a deployment-wide run budget, and bounded recovery tool calls, iterations, retries, and deadline. API request limits use the trusted transport peer and a deployment-wide window. Render peers can be shared across visitors. Session quotas are separate, and the API ignores client-supplied forwarded IP headers. Set an invite code for a restricted judging event. Rate-limit counters are process-local and start fresh on restart.

## Hosted verification

Set `GHOSTPROCESS_HOSTED_FRONTEND_URL` to your Render HTTPS origin and run the following from `frontend/`. The API defaults to the same origin. Set `GHOSTPROCESS_HOSTED_DEMO_ACCESS_CODE` if enabled. The test uses live inference credits.

```sh
npm ci
npx playwright install chromium
npx playwright test hosted.spec.ts
```

The test checks both health endpoints, frontend loading and connectivity, scoped failure injection, a real agent investigation, approval, execution, independent verification, an actual report download, and a mobile viewport. The test fails if the hosted agent escalates or fails to verify this case. Its actions run in a newly created demo session.
