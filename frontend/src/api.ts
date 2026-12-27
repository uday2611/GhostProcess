export type Environment = { id: string; name: string; steps: { id: string; service: string }[] };
export type RecordState = { step: string; service: string; status: string; data: Record<string, string | number>; updated_at: string };
export type Workflow = { id: string; environment: string; subject: Record<string, string | number>; status: "complete" | "stalled"; current_step: string | null; records: RecordState[] };
export type Incident = { id: string; workflow_id: string; rule_id: string; step: string; severity: string; status: "open" | "resolved" | "closed"; expected: string; observed: string; event_sequences: number[]; created_at: string; environment: string };
export type OperatorAction = {
  id: number; environment: string; workflow_id: string; action: "incident_closed" | "workflow_reset";
  incident_id: string | null; step: string | null; rule_id: string | null; reason: string; created_at: string;
};
export type Service = { service: string; status: "healthy" | "unavailable"; unavailable_until: string | null };
export type WorkflowEvent = { sequence: number; step: string; service: string; outcome: string; occurred_at: string };
export type Status = "queued" | "running" | "awaiting_approval" | "recovered" | "escalated" | "cancelled";
export type Phase = "observation" | "investigation" | "diagnosis" | "planning" | "authorization" | "execution" | "verification";
export type Summary = { id: string; incident_id: string; workflow_id: string; environment: string; workflow_reference: string; status: Status; phase: Phase | null; verified: boolean };
export type PreviewRecord = { step: string; service: string; status: string; data: Record<string, string | number> | null };
export type ActionPreview = {
  current_records: PreviewRecord[]; proposed_records: PreviewRecord[]; affected_steps: string[];
  dependencies: { from_step: string; to_step: string; proposed_update: boolean }[];
  invariants: { step: string; check: string; expected: string; predicted: "satisfied" | "violated"; observation: string | null }[];
  potential_consequences: string[]; affected_records: number; automatic_record_limit: number; approval_reasons: string[];
};
export type Action = { id: string; tool: string; event_sequence: number; evidence_id: string; step: string; preconditions: string[]; expected_outcomes: string[]; risk: string; required_approval: string; verification_strategy: string[]; idempotency_key: string; preview: ActionPreview | null };
export type Challenge = { id: string; environment: string; workflow_ids: string[] };
export type Plan = { id: string; actions: Action[] };
export type Diagnosis = { symptoms: string[]; root_cause_hypothesis: string; supporting_evidence_ids: string[]; conflicting_evidence: string[]; confidence: number; missing_information: string[] };
export type Evidence = { id: string; tool: string; result: Record<string, unknown> };
export type Verification = { workflow_complete: boolean; verified_actions: string[]; remaining_invariants: string[]; passed: boolean };
export type Run = Omit<Summary, "workflow_reference" | "verified"> & { cancellation_requested: boolean; failure_reason: string | null; diagnostic: Diagnosis | null; plan: Plan | null; evidence: Evidence[]; verification: Verification[] };
export type Activity = { id: number; kind: string; summary: string; created_at: string; phase?: Phase; tool?: string };
export type ToolAudit = { id: number; environment: string; run_id: string; tool: string | null; summary: string; created_at: string };
export type ProviderStatus = { configured: boolean; issue: "disabled" | "missing_api_key" | "missing_model" | null };
export type DemoInfo = { public_demo: boolean; access_code_required: boolean; storage: "ephemeral" | "configured" };
export type DemoStatus = { expires_at: string; runs_remaining: number; mutations_remaining: number };
export type DemoGrant = DemoStatus & { token: string };
export const demoStorageKey = "ghostprocess.demo";

export function storedDemoGrant(): DemoGrant | null {
  try {
    const raw = JSON.parse(sessionStorage.getItem(demoStorageKey) ?? "null");
    return typeof raw?.token === "string" && Date.parse(raw.expires_at) > Date.now() ? raw : null;
  } catch {
    return null;
  }
}
export const providerMessage = (issue: ProviderStatus["issue"]) => {
  if (issue === "missing_api_key") return "The backend LLM API key is missing. Add the key to enable investigations.";
  if (issue === "missing_model") return "The backend LLM model is missing. Configure a model to enable investigations.";
  return "The backend LLM provider is disabled. Configure it to start new investigations.";
};
export type Analytics = { total_runs: number; verified_recoveries: number; escalated_runs: number; awaiting_approval: number; active_investigations: number; patterns: { environment: string; tool: string; step: string; verified_runs: number }[] };
export type MemoryCase = { run_id: string; environment: string; step: string; rule_id: string; historical_hypothesis: string; evidence_patterns: string[]; actions: string[]; outcome: "verified" };
export type EnvironmentData = { environment: Environment; workflows: Workflow[]; incidents: Incident[]; services: Service[] };

const base = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "") + "/api/v1";
export const recovery = "/recovery/runs";
export const environmentPath = (id: string) => `/environments/${encodeURIComponent(id)}`;

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
  }
}

async function failure(response: Response) {
  const body = await response.json().catch(() => null);
  const details = Array.isArray(body?.detail) ? body.detail.map((item: { msg?: string }) => item.msg).filter(Boolean).join(" ") : body?.detail;
  if (response.status === 429 && details === "The demo session request limit was reached.") {
    return new ApiError("Too many demo requests. Wait a minute, then try again.", 429);
  }
  return new ApiError(typeof details === "string" && details ? details : `Request failed (${response.status}).`, response.status);
}

export async function request<T>(
  path: string, options: { token?: string; signal?: AbortSignal; body?: object } = {},
): Promise<T> {
  try {
    const timeout = AbortSignal.timeout(12_000);
    const token = options.token ?? (path.startsWith("/environments") ? storedDemoGrant()?.token : undefined);
    const response = await fetch(base + path, {
      cache: "no-store",
      signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
      method: options.body ? "POST" : "GET",
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options.body ? { "Content-Type": "application/json" } : {}),
      },
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
    if (!response.ok) throw await failure(response);
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError || options.signal?.aborted) throw error;
    throw new ApiError("Could not reach the backend. Check the connection and retry.", 0);
  }
}

export async function loadEnvironments(signal: AbortSignal): Promise<EnvironmentData[]> {
  const catalog = await request<Environment[]>("/environments", { signal });
  return Promise.all(catalog.map(async (environment) => {
    const path = environmentPath(environment.id);
    const [workflows, incidents, services] = await Promise.all([
      request<Workflow[]>(path + "/workflows", { signal }),
      request<Incident[]>(path + "/incidents?status=all", { signal }),
      request<Service[]>(path + "/services/health", { signal }),
    ]);
    return { environment, workflows, incidents: incidents.map((incident) => ({ ...incident, environment: environment.id })), services };
  }));
}

export async function readActivity(
  runId: string, token: string, cursor: number, signal: AbortSignal,
  receive: (activity: Activity) => void,
): Promise<boolean> {
  const response = await fetch(`${base}${recovery}/${runId}/activity`, {
    signal, cache: "no-store",
    headers: { Authorization: `Bearer ${token}`, Accept: "text/event-stream", "Last-Event-ID": String(cursor) },
  });
  if (!response.ok) throw await failure(response);
  if (!response.body || !response.headers.get("content-type")?.includes("text/event-stream")) {
    throw new Error("The server did not return a live activity stream.");
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (!signal.aborted) {
      const { value, done } = await reader.read();
      if (done) return false;
      buffer += value;
      buffer = buffer.replace(/\r\n/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const lines = buffer.slice(0, boundary).split("\n");
        buffer = buffer.slice(boundary + 2);
        const event = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
        const data = lines.filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trimStart()).join("\n");
        if (event === "activity" && data) receive(JSON.parse(data) as Activity);
        if (event === "status") return true;
        boundary = buffer.indexOf("\n\n");
      }
    }
    return false;
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}

export async function loadTimeline(runId: string, token: string, signal: AbortSignal): Promise<Activity[]> {
  const events: Activity[] = [];
  let cursor = 0;
  while (!signal.aborted) {
    const page = await request<Activity[]>(`${recovery}/${runId}/timeline?after=${cursor}`, { token, signal });
    events.push(...page);
    if (page.length < 100) break;
    cursor = page[page.length - 1].id;
  }
  return events;
}

export async function downloadReport(runId: string, token: string) {
  const response = await fetch(`${base}${recovery}/${runId}/report`, {
    headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(12_000), cache: "no-store",
  });
  if (!response.ok) throw await failure(response);
  const file = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = file;
  anchor.download = `ghostprocess-case-${runId}.txt`;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(file), 1000);
}

export const label = (value: string) => value.replaceAll("_", " ")
  .replace(/\b(erp|ats|llm|api)\b/gi, (word) => word.toUpperCase())
  .replace(/^./, (letter) => letter.toUpperCase());
export const shortId = (value: string) => value.slice(0, 8).toUpperCase();
export const timestamp = (value: string) => new Intl.DateTimeFormat(undefined, {
  month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
}).format(new Date(value));
