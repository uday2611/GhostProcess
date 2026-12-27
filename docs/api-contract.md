# API contract

## Phase 0

The backend uses HTTP and serves JSON at `GET /api/v1/health`. The default backend address is `http://127.0.0.1:8000`. The frontend uses this endpoint to check whether it can reach the API.

| Request | Status | JSON body |
| --- | --- | --- |
| `GET /api/v1/health` | 200 | `{"status":"ok"}` |

The endpoint accepts no parameters or body and requires no authentication. A 200 with `status` set to `ok` confirms that the API process accepted and answered the request. It makes no database queries or LLM calls. The frontend reports a connection failure on a network error, timeout, non-200 response, or unexpected payload.

FastAPI publishes the machine-readable schema at `/openapi.json` and interactive docs at `/docs`. Browser clients calling the API from a different origin must use an origin listed in `GHOSTPROCESS_CORS_ORIGINS`. Vite proxies relative `/api` requests during local development.

## Phase 1 observation API

All paths below start with `/api/v1`. The read-only endpoints expose synthetic observations suitable for an agent. An unknown environment or workflow returns 404. Workflow IDs are UUIDs.

| Request | 200 response |
| --- | --- |
| `GET /environments` | Array of environments with `id`, `name`, and ordered `steps` containing `id` and `service` |
| `GET /environments/{environment}/workflows` | Array of workflow states |
| `GET /environments/{environment}/workflows/{workflow_id}` | One workflow state |
| `GET /environments/{environment}/events` | Array of observed events, ascending by sequence. Optional `workflow_id`, `after` (exclusive sequence, default 0), and `limit` (default 100, range 1–500). |
| `GET /environments/{environment}/services/health` | Array of services with `service`, `status` (`healthy` or `unavailable`), and nullable `unavailable_until` |
| `GET /environments/{environment}/incidents` | Array of open incidents, optionally filtered by `workflow_id` |

A workflow state contains `id`, `environment`, `subject` (synthetic business fields), `status` (`complete` or `stalled`), nullable `current_step` (last contiguous completed step), and ordered `records`. Each record has `step`, `service`, `status`, `data`, and `updated_at`. An absent projection has no record. Each event contains `sequence`, `message_id`, `workflow_id`, `step`, `service`, `outcome`, `payload`, and `occurred_at`. Each incident contains `id`, `workflow_id`, `rule_id`, `step`, `severity`, `status`, `expected`, `observed`, `event_sequences`, and `created_at`. Timestamps are UTC.

## Phase 1 operator API

Operator requests require `Authorization: Bearer <simulation token>`. They return 401 for an invalid or missing token, and 503 if operator access is disabled. The fault injection operation is omitted from the public OpenAPI schema.

| Request | Body | Success |
| --- | --- | --- |
| `POST /environments/{environment}/failures` | `workflow_id`, `fault`, optional `step`, optional `outage_seconds` (1–3600, only for an outage) | 200 with `workflow_id` |
| `POST /environments/{environment}/incidents/{incident_id}/close` | `reason` (1–500 characters after trimming) | 200 with the closure entry |
| `POST /environments/{environment}/workflows/{workflow_id}/reset` | Optional `incident_id` to guard against a stale investigation | 200 with the reset entry |
| `GET /environments/operator-actions` | None, optional query `limit` (default 250, maximum 500) | 200 with newest entries first |
| `POST /environments/{environment}/reset` | None | 200 with `environment` and `workflow_count` |

Closing sets an open incident to `closed` and records the reason without modifying business records. A workflow reset restores only the selected workflow and removes it from its current challenge. Both return 409 for a queued, running or approval-pending recovery on the workflow. An active outage on another workflow also blocks a single reset. Run reports and operator entries persist across workflow resets. Each entry includes the action, environment, workflow ID, UTC timestamp, reason and any associated incident ID, step and rule. Neither action records a verified recovery.

Supported operator fault values are `dropped_webhook`, `stale_state`, `missing_record`, `duplicate_event`, `service_outage`, `failed_notification`, `out_of_order`, and `malformed_payload`. The default target is the third step, except for notification failures, which always target the last step. Missing downstream records and out-of-order events require a step with a predecessor. Invalid fault parameters return 422. If the workflow already has an injected scenario, or an outage is active in the environment, injection returns 409. An environment reset restores healthy fixtures and clears the environment's observations, incidents, outages, and evaluator labels in a single transaction.

The trusted evaluation harness reads ground truth directly from the database. Operator credentials and evaluation database access belong outside the agent tool boundary.

## Phase 2 recovery API

All recovery routes require the simulation operator bearer token. Paths start with `/api/v1`.

| Request | Body | Success |
| --- | --- | --- |
| `POST /recovery/runs` | `{"incident_id":"<UUID>"}` | 202 with the queued run |
| `GET /recovery/runs/{run_id}` | None | 200 with run status, diagnostic output, plan, and verification history |
| `POST /recovery/runs/{run_id}/approval` | `{"plan_id":"<UUID>","approved":true}` | 202 with the queued run |
| `POST /recovery/runs/{run_id}/cancel` | None | 202 with the cancellation request recorded |
| `GET /recovery/runs/{run_id}/activity` | Optional `Last-Event-ID` header | 200 SSE stream of fixed activity summaries. Reconnect with the last seen ID to resume. |

Statuses are `queued`, `running`, `awaiting_approval`, `recovered`, `escalated`, and `cancelled`. A 404 means the run or requested incident is unknown. A 409 means the incident is closed, the workflow already has an active recovery run, the approval targets an inactive plan, or the run has finished. Starting recovery returns 503 if no LLM is configured. A run can pause for approval and resume the exact persisted plan. SSE closes when a run finishes or pauses for approval. It carries fixed summaries and routing IDs. The run detail exposes structured, evidence-linked diagnostics separately.

## Phase 3 console reads

The bearer-authenticated `GET /api/v1/recovery/runs` returns recent run summaries with workflow reference, phase, status, and a backend-verified flag. The optional `limit` defaults to 100, with a maximum of 500. Active runs sort first. `GET /api/v1/recovery/runs/audit` returns the most recent sanitized tool activity within the same limit range. `GET /api/v1/recovery/runs/analytics` returns measured run counts and patterns from independently verified runs. `GET /api/v1/recovery/runs/provider` reports whether the recovery reasoner is configured. The incident list accepts `status=all` to include resolved and manually closed incidents until reset. SSE activity may include a typed phase field on graph transitions. The console uses these phase events for the live graph and reloads the run detail for evidence and verification.

## Phase 4 challenge and recovery reads

Operator routes require the same simulation bearer token. `POST /api/v1/environments/{environment}/challenges` accepts `{}` for a fresh seed or `{"seed":42}` for a reproducible challenge. It returns 201 with `id`, `environment`, and `workflow_ids`. `GET /api/v1/environments/{environment}/challenges/{id}` returns the same routing fields. The chosen environment must have clean demo fixtures. A 409 indicates that it must be reset first. Ground-truth labels and seed values are held by the evaluator and omitted from responses.

Recovery run actions include a pre-execution counterfactual preview. The preview shows baseline and proposed projections, affected service steps and dependency links, predicted invariant outcomes, potential side effects, and the configured threshold for automatic authorization. An absent preview on an older run means that run predates preview capture.

`GET /api/v1/recovery/runs/memory` returns recent independently verified cases with recorded historical hypotheses, structured evidence patterns, and verified action types. `GET /api/v1/recovery/runs/{id}/timeline?after=0` returns up to 100 recorded activity entries in sequence order. Use the last entry ID as the next cursor. `GET /api/v1/recovery/runs/{id}/report` returns an authenticated plain-text attachment with incident details, chronology, evidence, hypothesis, actions, verification, and limitations.

## Phase 5 degraded provider states

`GET /api/v1/recovery/runs/provider` reports `configured` and a nullable `issue` of `disabled`, `missing_api_key`, or `missing_model`. Recovery starts return 503 while a provider is unconfigured. An active run affected by a rate limit or upstream outage escalates with a sanitized `failure_reason` of `provider_rate_limited` or `provider_unavailable`. API responses use `Cache-Control: no-store`.

## Phase 6 deployment

| Request | Result |
| --- | --- |
| `GET /api/v1/health` | Process liveness with `{"status":"ok"}` |
| `GET /api/v1/ready` | `{"status":"ready"}` when the database responds and any required LLM is configured. Returns 503 otherwise. |
| `GET /api/v1/demo` | Public demo flag, invite-code requirement, and storage policy |
| `POST /api/v1/demo/sessions` | 201 with a bearer `token`, `expires_at`, and remaining run and mutation quotas. Accepts `{}` or `{"access_code":"..."}`. |
| `GET /api/v1/demo/sessions/current` | Expiry and remaining quotas for the authenticated session |

In public demo mode, environment and recovery operations require the demo bearer token. Missing or expired tokens return 401 with code `demo_session_required`. Session creation returns 403 for an invalid invite code when an invite code is configured. Rate and quota violations return 429, and time-based limits provide a `Retry-After` header. Oversized API mutation bodies return 413. Attempts count toward quotas to bound malformed and repeated requests.
