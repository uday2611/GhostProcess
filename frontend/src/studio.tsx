import { Activity as Pulse, ArrowRight, CircleCheck, FileSearch, GitBranch, History, Radio, ShieldCheck, Square, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { type Activity, type ActionPreview, type Incident, label, type Phase, type Plan, providerMessage, readActivity, recovery, request, type Run, shortId, timestamp } from "./api";
import { useConsole, useResource } from "./console";
import { OperatorControls } from "./OperatorControls";
import { ReportDownload } from "./replay";
import { Badge, Empty, Loading, Notice, OperatorGate, PageHeading, Panel, RunBadge } from "./ui";

const phases: { id: Phase; title: string }[] = [
  { id: "observation", title: "Observe" }, { id: "investigation", title: "Investigate" },
  { id: "diagnosis", title: "Diagnose" }, { id: "planning", title: "Plan" },
  { id: "authorization", title: "Authorize" }, { id: "execution", title: "Execute" },
  { id: "verification", title: "Verify" },
];
const providerFailures: Record<string, string> = {
  provider_rate_limited: "The LLM provider rate-limited this investigation. Start another run when capacity is available.",
  provider_unavailable: "The LLM provider was unavailable. Start another run once the provider is reachable.",
  provider_error: "The LLM provider request failed. Check the provider configuration, then start another run.",
  invalid_model_output: "The AI model kept returning answers the agent could not use, so nothing was changed and this run was sent for review. Start another run to try again.",
  timeout: "The AI model took too long to respond, so this run stopped and was sent for review. Start another run to try again.",
};

const nextSteps: Record<string, string> = {
  expected_progress: "Check whether the delivery for this step was ever sent. If no delivery was recorded, there is nothing safe to replay, so ask the source system to send it again.",
  matching_projection: "The delivery was accepted but its record is missing or out of date. Start another run, or rebuild the record from the accepted delivery.",
  single_message_delivery: "Check that the service applied the first delivery and ignored the repeat. Don't replay it, because that could repeat a completed action.",
  valid_event_payload: "Ask the source system to send the delivery again with the correct IDs. Replaying the current one would repeat the same error.",
  causal_delivery: "Confirm the earlier step is complete, then start another run to replay the early delivery.",
  service_accepts_delivery: "Wait for the service to come back, then start another run to replay the delivery.",
  notification_delivered: "Check the notification service, then start another run to retry the message.",
};

function Counterfactual({ preview, review }: { preview: ActionPreview; review: boolean }) {
  return <details className="disclosure counterfactual" open={review}>
    <summary><span>Preview changes</span><Badge tone={preview.approval_reasons.length ? "amber" : "cyan"}>{preview.affected_records} affected {preview.affected_records === 1 ? "record" : "records"}</Badge></summary>
    <div className="action-notes">
      <p>This preview shows what would change. Automatic approval limit: {preview.automatic_record_limit} {preview.automatic_record_limit === 1 ? "record" : "records"}.</p>
      {preview.approval_reasons.includes("blast_radius") && <Notice>Blast radius exceeds the automatic approval limit.</Notice>}
      <div className="preview-grid">
        <section><h4>Current state</h4>{preview.current_records.map((record) => <div className="preview-record" key={record.step}>
          <strong>{label(record.service)}</strong><Badge tone={record.status === "complete" ? "cyan" : "amber"}>{label(record.status)}</Badge>
          {record.data?.reference && <small className="mono">{record.data.reference}</small>}
        </div>)}</section>
        <section><h4>Proposed state</h4>{preview.proposed_records.map((record) => <div className="preview-record" key={record.step}>
          <strong>{label(record.service)}</strong><Badge tone="cyan">{label(record.status)}</Badge>
          {record.data?.reference && <small className="mono">{record.data.reference}</small>}
        </div>)}</section>
      </div>
      {(preview.dependencies.length > 0 || preview.invariants.length > 0) && <details className="extra-checks">
        <summary>Other steps and workflow rules</summary>
      {!!preview.dependencies.length && <><h4>Other steps involved</h4><ul>{preview.dependencies.map((link) => <li key={`${link.from_step}:${link.to_step}`}>
        {label(link.from_step)} → {label(link.to_step)} · {link.proposed_update ? "Projected update" : "Dependency only"}
      </li>)}</ul></>}
      {!!preview.invariants.length && <><h4>Rules the repair must satisfy</h4><ul>{preview.invariants.map((item) => <li key={`${item.step}:${item.check}`}>
        {label(item.step)} · {item.expected} <strong className={item.predicted === "violated" ? "tone-amber" : "tone-cyan"}>Predicted {item.predicted}</strong>
        {item.observation && <span> ({item.observation})</span>}
      </li>)}</ul></>}
      </details>}
      <h4>Potential consequences</h4>{preview.potential_consequences.length ? <ul>{preview.potential_consequences.map((message) => <li key={message}>{message}</li>)}</ul> :
        <p>None predicted within this isolated workflow.</p>}
    </div>
  </details>;
}

export function PlanActions({ plan }: { plan: Plan }) {
  return <ol className="action-list">{plan.actions.map((action) => <li key={action.id} className="action-card">
    <div className="action-heading"><div><strong>{label(action.tool)}</strong><span className="mono">Event #{action.event_sequence} · {label(action.step)}</span></div>
      <Badge tone={action.required_approval === "human" ? "amber" : "cyan"}>{action.risk === "sensitive" ? "Sensitive" : action.required_approval === "human" ? "Scope approval" : "Low risk"}</Badge></div>
    <dl className="action-fields">
      <div><dt>Approval</dt><dd>{action.required_approval === "human" ? "Human approval required" : "Automatic if preconditions hold"}</dd></div>
      <div><dt>Expected outcome</dt><dd>{action.expected_outcomes.join(" ")}</dd></div>
    </dl>
    <details className="disclosure"><summary>Checks before and after the repair</summary><div className="action-notes">
      <h4>Preconditions</h4><ul>{action.preconditions.map((item) => <li key={item}>{item}</li>)}</ul>
      <h4>Verification</h4><ul>{action.verification_strategy.map((item) => <li key={item}>{item}</li>)}</ul>
      <p className="mono">Evidence {shortId(action.evidence_id)}</p><p className="mono">Idempotency key {action.idempotency_key}</p>
    </div></details>
    {action.preview && <Counterfactual preview={action.preview} review={action.required_approval === "human"} />}
  </li>)}</ol>;
}

export function ApprovalControls({ run, onDecision }: { run: Run; onDecision: () => void }) {
  const { token, refresh } = useConsole();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState(false);
  async function decide(approved: boolean) {
    if (!run.plan) return;
    setBusy(approved ? "approve" : "reject");
    setError("");
    try {
      await request(`${recovery}/${run.id}/approval`, { token, body: { plan_id: run.plan.id, approved } });
      setSubmitted(true);
      onDecision();
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save the decision.");
    } finally {
      setBusy("");
    }
  }
  if (submitted) return <Notice success>Decision recorded. The run is updating.</Notice>;
  return <div className="approval-controls">{error && <Notice>{error}</Notice>}
    <div className="button-row"><button className="btn danger" disabled={!!busy} onClick={() => void decide(false)}>{busy === "reject" ? "Rejecting…" : "Reject plan"}</button>
      <button className="btn primary" disabled={!!busy} onClick={() => void decide(true)}><ShieldCheck size={16} aria-hidden="true" />{busy === "approve" ? "Approving…" : "Approve plan"}</button></div></div>;
}

function useActivity(runId: string, token: string, refresh: () => void, active: boolean) {
  const [events, setEvents] = useState<Activity[]>([]);
  const [state, setState] = useState<"connecting" | "live" | "closed" | "disconnected">("connecting");
  const [attempt, setAttempt] = useState(0);
  const cursor = useRef(0);
  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    let flush: number | undefined;
    function receive(entry: Activity) {
      if (controller.signal.aborted || entry.id <= cursor.current) return;
      cursor.current = entry.id;
      setEvents((previous) => [...previous, entry].slice(-250));
      setState("live");
      window.clearTimeout(flush);
      flush = window.setTimeout(refresh, 150);
    }
    setState("connecting");
    void readActivity(runId, token, cursor.current, controller.signal, receive).then((closed) => {
      if (!controller.signal.aborted) {
        setState(closed ? "closed" : "disconnected");
        refresh();
      }
    }).catch(() => { if (!controller.signal.aborted) setState("disconnected"); });
    return () => { controller.abort(); window.clearTimeout(flush); };
  }, [runId, token, refresh, active, attempt]);
  return { events, state, retry: () => setAttempt((previous) => previous + 1) };
}

function AgentPhases({ phase, run }: { phase?: Phase | null; run?: Run }) {
  const index = phases.findIndex((item) => item.id === phase);
  const verified = run?.status === "recovered" && run.verification.at(-1)?.passed;
  return <ol className="agent-phases" aria-label="Agent recovery phases">{phases.map((item, position) => {
    const stopped = run?.status === "escalated" && index === position;
    const current = index === position && !verified && !stopped;
    return <li key={item.id} aria-current={current ? "step" : undefined}
      className={stopped ? "waiting" : verified ? "verified" : current ? (run?.status === "awaiting_approval" ? "waiting" : "current") : position < index ? "passed" : ""}>
      <span>{stopped ? <TriangleAlert size={16} aria-label="Escalated" /> : verified || position < index ? <CircleCheck size={16} /> : <span className="phase-dot" />}</span>{item.title}
    </li>;
  })}</ol>;
}

function StudioRun({ runId, incident }: { runId: string; incident?: Incident }) {
  const { token, refresh } = useConsole();
  const [error, setError] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const load = useCallback((signal: AbortSignal) => request<Run>(`${recovery}/${runId}`, { token, signal }), [runId, token]);
  const details = useResource(load, 7_000);
  const run = details.data;
  const active = !run || run.status === "queued" || run.status === "running";
  const stream = useActivity(runId, token, details.refresh, active);
  const latestPhase = [...stream.events].reverse().find((event) => event.phase)?.phase;
  const phase = active ? latestPhase || run?.phase : run?.phase || latestPhase;
  const verification = run?.verification.at(-1);
  const duplicateReview = run?.status === "escalated" && run.failure_reason === "insufficient_evidence"
    && !run.plan && !verification && incident?.id === run.incident_id && incident.rule_id === "single_message_delivery";
  const invalidDelivery = run?.failure_reason === "insufficient_evidence" && incident?.rule_id === "valid_event_payload";
  const planSection = useRef<HTMLDivElement>(null);
  const outcome = useRef<HTMLDivElement>(null);
  const decidedHere = useRef(false);
  useEffect(() => {
    if (decidedHere.current && !active && run?.status !== "awaiting_approval") {
      decidedHere.current = false;
      outcome.current?.focus();
    }
  }, [active, run?.status]);
  useEffect(() => {
    if (run && ["awaiting_approval", "recovered", "escalated", "cancelled"].includes(run.status)) refresh();
  }, [run?.status, refresh]);
  async function cancel() {
    setCancelling(true);
    setError("");
    try {
      await request(`${recovery}/${runId}/cancel`, { token, body: {} });
      details.refresh();
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not cancel the run.");
    } finally { setCancelling(false); }
  }
  return <>
    {details.error && <Notice retry={details.refresh}>{details.error}</Notice>}
    {error && <Notice>{error}</Notice>}
    {run && <div ref={outcome} tabIndex={-1} className="run-summary">
      <div role="status">
        {active && <div className="decision-hint">
          <Radio size={22} /><span>The agent is working. This usually takes under a minute, but can take up to four. Results appear below as they arrive.</span>
        </div>}
        {run.status === "awaiting_approval" && <div className="decision-hint">
          <ShieldCheck size={22} /><span>The agent needs your approval. Check what will change before it continues.</span>
          <button className="btn primary" onClick={() => {
            planSection.current?.focus();
            planSection.current?.scrollIntoView({ block: "start" });
          }}>Review plan <ArrowRight size={15} /></button>
        </div>}
        {run.status === "recovered" && verification?.passed && <div className="decision-hint success">
          <CircleCheck size={22} />Independent checks passed. Download the report or replay the investigation.
        </div>}
      </div>
      <Panel title={incident ? "Affected step · " + label(incident.step) : "Recovery run"} description={`Run ${shortId(runId)} · Incident ${shortId(run.incident_id)}`}
      action={<div className="button-row"><RunBadge status={run.status} verified={!!verification?.passed} />
        {(active || run.status === "awaiting_approval") && <button className="btn small" onClick={() => void cancel()} disabled={cancelling || run.cancellation_requested}><Square size={13} />{run.cancellation_requested ? "Cancellation requested" : "Cancel run"}</button>}</div>}>
      {incident && <div className="run-observation"><p><strong>Detected</strong> · {incident.observed}</p><p><strong>Expected</strong> · {incident.expected}</p><small>Rule · {label(incident.rule_id)}</small></div>}

      <div className="panel-footer button-row">
        <Link className="btn small" to={`/investigations/${runId}/replay`}><History size={15} />Replay case</Link>
        <ReportDownload runId={runId} />
      </div>
    </Panel><AgentPhases phase={phase} run={run} /></div>}
    {!run && !details.error && <Loading>Loading recovery run…</Loading>}
    {duplicateReview && <Notice>Duplicate delivery detected. The agent stopped at planning and sent this case for review.</Notice>}
    {invalidDelivery && <Notice>The delivery contains missing or inconsistent IDs. The agent couldn't safely identify which record to repair.
      {incident.status === "open" && " Choose Close incident to record your decision, or Reset workflow to start a fresh simulation."}</Notice>}
    {!invalidDelivery && !duplicateReview && run?.failure_reason && <Notice>{providerFailures[run.failure_reason] || `${label(run.failure_reason)}. This run was escalated for review.`}</Notice>}
    <div className="detail-grid studio-grid">
      <div className="content-stack flush">
        {duplicateReview ? <Panel title="Why the agent stopped" action={<Badge tone="amber">Review needed</Badge>}>
          <div className="content-stack">
            <p>The same message ID appeared more than once. Replaying the message could repeat an action that already succeeded.</p>
            <div className="finding">
              <ShieldCheck size={19} className="tone-amber" />
              <div><strong>No repair was attempted</strong>
                <p>There’s no plan to approve or repair to verify. Check whether the service accepted the first delivery and ignored the second.</p>
              </div>
            </div>
            <div className="button-row">
              <Link className="btn primary" to={`/workflows?environment=${run.environment}&workflow=${run.workflow_id}`}>Review delivery events <ArrowRight size={15} /></Link>
              <Link className="btn" to="/approvals">Try a missing record</Link>
            </div>
          </div>
        </Panel> : <>
        <div tabIndex={-1} ref={planSection} className="plan-section"><Panel title="Recovery plan" description={run?.status === "awaiting_approval" ? "Review the changes below, then approve or reject this plan." : "The changes the agent proposed"}>
          {run?.plan ? <><PlanActions plan={run.plan} />
            {run.status === "awaiting_approval" && <ApprovalControls key={run.plan.id} run={run} onDecision={() => { decidedHere.current = true; details.refresh(); }} />}
          </> : incident && run?.status === "escalated" ? <div className="content-stack"><div className="finding">
            <ShieldCheck size={19} className="tone-amber" />
            <div><strong>No automatic repair was applied</strong><p>Recommended next step: {nextSteps[incident.rule_id] || "Review the collected evidence, then decide how to repair this step."}</p></div>
          </div></div> : <Empty title="No plan recorded" description="A plan appears after the agent identifies an evidence-backed action." />}
        </Panel></div>
        <Panel title="Independent verification">
          {run?.verification.length ? <div className="content-stack">{run.verification.map((attempt, index) => <div key={index} className="finding">
            {attempt.passed ? <CircleCheck size={19} className="tone-green" /> : <TriangleAlert size={19} className="tone-amber" />}
            <div><strong>{attempt.passed ? "Recovery verified" : "Verification found remaining inconsistencies"}</strong>
              <p>{attempt.verified_actions.length} verified actions · Workflow {attempt.workflow_complete ? "complete" : "incomplete"}</p>
              {!!attempt.remaining_invariants.length && <small>{attempt.remaining_invariants.map((item) => label(item.replace(":", " · "))).join(", ")}</small>}</div>
          </div>)}</div> : <Empty icon={ShieldCheck} title="No verification result" description="A recovery is marked verified only after independent backend checks pass." />}
        </Panel>
        </>}
      </div>
      <div className="content-stack flush">
        <Panel title="What went wrong?" description="The agent’s diagnosis and supporting evidence">
          {run?.diagnostic ? <div className="content-stack">
            <div className="diagnosis"><Badge tone="amber">{Math.round(run.diagnostic.confidence * 100)}% confidence</Badge><p>{run.diagnostic.root_cause_hypothesis}</p></div>
            <div className="diagnostic-list"><h3>Symptoms</h3><ul>{run.diagnostic.symptoms.map((item) => <li key={item}>{item}</li>)}</ul></div>
            <div className="diagnostic-list"><h3>Evidence references</h3><p className="mono">{run.diagnostic.supporting_evidence_ids.map(shortId).join(" · ") || "None recorded"}</p></div>
            {run.diagnostic.conflicting_evidence.length > 0 && <div className="diagnostic-list"><h3>Conflicting evidence</h3><p className="mono">{run.diagnostic.conflicting_evidence.map(shortId).join(" · ")}</p></div>}
            {run.diagnostic.missing_information.length > 0 && <div className="diagnostic-list"><h3>Missing information</h3><ul>{run.diagnostic.missing_information.map((item) => <li key={item}>{item}</li>)}</ul></div>}
          </div> : incident ? <div className="content-stack"><div className="finding">
            <TriangleAlert size={19} className="tone-amber" />
            <div><strong>{label(incident.step)}: {incident.observed}</strong><p>Expected: {incident.expected}</p>
              <small>Found by the rule check. {active ? "The AI diagnosis will replace this when it is ready." : "The AI diagnosis did not complete."}</small></div>
          </div></div> : <Empty title="No diagnosis recorded" description="A diagnosis appears once the investigation records sufficient evidence." />}
        </Panel>
        <Panel title="Agent activity" description="Most recent steps first"
          action={<Badge tone={stream.state === "live" && active ? "cyan" : "muted"}>{stream.state === "live" && active ? "Live" : stream.state === "closed" ? "History" : label(stream.state)}</Badge>}>
          {stream.state === "disconnected" && <Notice retry={stream.retry}>The stream disconnected. Run details still refresh.</Notice>}
          {stream.events.length ? <ol className="activity-list" aria-label="Agent activity history">{[...stream.events].reverse().slice(0, 40).map((entry) => <li key={entry.id}>
            <span className={entry.phase ? "timeline-dot active" : "timeline-dot"} aria-hidden="true" />
            <div><strong>{entry.phase ? phases.find((item) => item.id === entry.phase)?.title : entry.tool ? label(entry.tool) : label(entry.kind)}</strong>
              <p>{entry.summary}</p><time dateTime={entry.created_at}>{timestamp(entry.created_at)}</time></div>
          </li>)}</ol> : <Empty icon={Radio} title="Waiting for activity" description="Agent stage changes and tool summaries will appear here." />}
        </Panel>
        <Panel title="Collected evidence" description="Open a tool to see what the agent found">
          {run?.evidence.length ? <div className="content-stack">{run.evidence.map((item) => <details key={item.id} className="disclosure">
            <summary><span>{label(item.tool)}</span><span className="mono">{shortId(item.id)}</span></summary>
            <pre>{JSON.stringify(item.result, null, 2)}</pre>
          </details>)}</div> : <Empty icon={FileSearch} title="No evidence collected" description="Read tool results will appear as the agent investigates." />}
        </Panel>
      </div>
    </div>
  </>;
}

export function InvestigationStudio() {
  const { runId } = useParams();
  const [params] = useSearchParams();
  const { token, connect, publicData, secured, refresh } = useConsole();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const incidents = (publicData.data ?? []).flatMap((group) => group.incidents);
  const runs = secured.data?.runs ?? [];
  const existing = runs.find((run) => run.id === runId);
  const incident = incidents.find((item) => item.id === (existing?.incident_id || params.get("incident")));
  const workflow = publicData.data?.find((item) => item.environment.id === incident?.environment)
    ?.workflows.find((item) => item.id === incident?.workflow_id);
  const active = runs.some((run) => run.workflow_id === workflow?.id && ["queued", "running", "awaiting_approval"].includes(run.status));
  async function start() {
    if (!incident) return;
    if (!token) { connect(); return; }
    setBusy(true);
    setError("");
    try {
      const run = await request<Run>(recovery, { token, body: { incident_id: incident.id } });
      refresh();
      navigate(`/investigations/${run.id}?incident=${incident.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start recovery.");
    } finally { setBusy(false); }
  }
  return <>
    <PageHeading title="Investigations" description={runId ? "See what went wrong, review the agent’s plan and check the result." : "Open a recovery run to follow the agent’s decisions."}
      actions={<>
        {workflow && incident && !active && (!runId || existing) &&
          <OperatorControls key={incident.id} workflow={workflow} incident={incident} disabled={busy} />}
        {incident?.status === "open" && !active && (!runId || (existing?.status === "escalated" && incident.rule_id !== "single_message_delivery") || existing?.status === "cancelled") &&
        <button className="btn primary" disabled={busy} onClick={() => void start()}><Pulse size={16} />{busy ? "Starting…" : "Investigate and Recover"}</button>}</>} />
    {error && <Notice retry={() => void start()}>{error}</Notice>}
    {secured.data && !secured.data.provider && <Notice>{providerMessage(secured.data.providerIssue)}</Notice>}
    {runId ? token ? <StudioRun key={runId} runId={runId} incident={incident} /> : <Panel title="Recovery run"><OperatorGate /></Panel> : <>
      {incident && <Panel title={label(incident.step)} description={`Incident ${shortId(incident.id)} · ${label(incident.environment)}`}
        action={<Badge tone={incident.status === "open" ? "red" : "muted"}>{label(incident.status)}</Badge>}>
        <div className="run-observation"><p><strong>Detected</strong> · {incident.observed}</p><p><strong>Expected</strong> · {incident.expected}</p><small>Rule · {label(incident.rule_id)}</small></div><AgentPhases />
      </Panel>}
      <Panel title={incident ? "Related runs" : "Recent recovery runs"} description="Select a run to open the investigation timeline">
        {!token ? <OperatorGate /> : secured.error ? <Notice retry={secured.refresh}>{secured.error}</Notice> : !secured.data ? <Loading /> :
          runs.filter((item) => !incident || item.workflow_id === incident.workflow_id).length ?
            <div className="list-rows">{runs.filter((item) => !incident || item.workflow_id === incident.workflow_id).map((item) => <Link
              key={item.id} to={`/investigations/${item.id}?incident=${item.incident_id}`}>
              <span className="icon-box tone-cyan"><GitBranch size={17} /></span><span><strong>{item.workflow_reference}</strong><small>{label(item.environment)} · {shortId(item.id)}</small></span>
              <RunBadge status={item.status} verified={item.verified} /><ArrowRight size={16} />
            </Link>)}</div>
            : <Empty title="No recovery runs" description="Choose an incident or inject a failure to begin." action={<Link to="/chaos-lab" className="btn">Open Chaos Lab <ArrowRight size={15} /></Link>} />}
      </Panel>
    </>}
  </>;
}
