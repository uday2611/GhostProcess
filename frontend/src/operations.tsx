import {
  Activity, ArrowRight, BookOpen, CircleCheck, ClipboardCheck, History, RefreshCw,
  ListChecks, Search, Shuffle, TriangleAlert, Zap,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  environmentPath, label, type MemoryCase, type OperatorAction, providerMessage, recovery, request, type Run, shortId, type Summary, timestamp, type ToolAudit,
} from "./api";
import { useConsole, useResource } from "./console";
import { OperatorControls } from "./OperatorControls";
import { ChallengeLab } from "./challenge";
import { ApprovalControls, PlanActions } from "./studio";
import { WorkflowMap, Badge, Empty, faultOptions, IncidentTable, Loading, Metric, Notice, OperatorGate, PageHeading, Panel, RunBadge } from "./ui";

export function ChaosLab() {
  const [params, setParams] = useSearchParams();
  const challenge = params.get("mode") === "challenge";
  function setMode(value: boolean) {
    const next = new URLSearchParams(params);
    if (value) next.set("mode", "challenge");
    else { next.delete("mode"); next.delete("challenge"); }
    setParams(next);
  }
  return <>
    <PageHeading title="Chaos Lab" description={challenge
      ? "Give the agent several problems to solve across two workflows."
      : "Create a problem in a sample workflow, then let the agent investigate."}
      actions={<div className="segmented" role="group" aria-label="Chaos Lab mode">
        <button type="button" aria-pressed={!challenge} onClick={() => setMode(false)}>Single failure</button>
        <button type="button" aria-pressed={challenge} onClick={() => setMode(true)}>Challenge mode</button>
      </div>} />
    {challenge ? <ChallengeLab /> : <SingleFailure />}
  </>;
}

function SingleFailure({ approvalDemo = false }: { approvalDemo?: boolean }) {
  const { publicData, secured, token, connect, refresh } = useConsole();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [resetId, setResetId] = useState<string | undefined>(location.state?.resetWorkflow);
  useEffect(() => {
    if (location.state?.resetWorkflow) navigate(location.pathname + location.search, { replace: true, state: null });
  }, [location, navigate]);
  const [fault, setFault] = useState<string>("missing_record");
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [injected, setInjected] = useState("");
  const nextStep = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (injected) nextStep.current?.focus();
  }, [injected]);
  const groups = publicData.data ?? [];
  const environment = approvalDemo ? "education" : params.get("environment") || "education";
  const group = groups.find((item) => item.environment.id === environment) ?? (approvalDemo ? undefined : groups[0]);
  const workflow = approvalDemo
    ? group?.workflows.find((item) => item.id === injected)
      ?? group?.workflows.find((item) => group.incidents.some((issue) =>
        issue.workflow_id === item.id && issue.status === "open" && issue.step === "erp_updated"))
      ?? group?.workflows.find((item) => item.status === "complete" && !group.incidents.some((issue) =>
        issue.workflow_id === item.id && issue.status === "open"))
    : group?.workflows.find((item) => item.id === params.get("workflow")) ?? group?.workflows[0];
  const scenario = faultOptions.find((item) => item[0] === fault);
  const steps = group?.environment.steps ?? [];
  const targetOptions = fault === "failed_notification" ? steps.slice(-1)
    : fault === "out_of_order" || fault === "missing_record" ? steps.slice(1) : steps;
  const actualStep = target || (fault === "failed_notification" ? steps.at(-1)?.id : steps[2]?.id);
  const incidents = (group?.incidents ?? []).filter((incident) => incident.status === "open" && incident.workflow_id === workflow?.id);
  const incident = (approvalDemo && incidents.find((item) => item.step === "erp_updated"))
    || incidents.find((item) => item.rule_id !== "expected_progress") || incidents[0];
  function chooseFault(value: string) {
    setFault(value);
    setTarget("");
    setError("");
    setInjected("");
  }
  function chooseWorkflow(environment: string, workflowId?: string) {
    setResetId(undefined);
    setParams(workflowId ? { environment, workflow: workflowId } : { environment });
    setTarget("");
    setError("");
    setInjected("");
  }
  async function inject(event: FormEvent) {
    event.preventDefault();
    if (!workflow || !group) return;
    if (!token) { connect(); return; }
    setResetId(undefined);
    setBusy("inject");
    setError("");
    setInjected("");
    try {
      await request(environmentPath(group.environment.id) + "/failures", {
        token, body: { workflow_id: workflow.id, fault, ...(target ? { step: target } : {}) },
      });
      setInjected(workflow.id);
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failure injection failed.");
    } finally { setBusy(""); }
  }
  async function recover() {
    if (!incident) return;
    if (!token) { connect(); return; }
    setBusy("recover");
    setError("");
    try {
      const run = await request<Run>(recovery, { token, body: { incident_id: incident.id } });
      refresh();
      if (!approvalDemo) navigate(`/investigations/${run.id}?incident=${incident.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Recovery could not start.");
    } finally { setBusy(""); }
  }
  if (approvalDemo) {
    if (publicData.error) return <Notice retry={publicData.refresh}>{publicData.error}</Notice>;
    if (!publicData.data) return <Loading />;
    if (!workflow || !group) return <Panel title="No plans awaiting approval">
      <Empty title="No available Education workflow" description="Review existing incidents before trying another simulation."
        action={<Link className="btn" to="/workflows?environment=education">View workflows</Link>} />
    </Panel>;
    return <section className="panel approval-example">
      <div className="example-guide">
        <span className="eyebrow"><ClipboardCheck size={16} /> Education simulation</span>
        <h2>{incident ? "Investigate the stalled workflow" : "Try an approval"}</h2>
        <p>{incident ? "Start the agent to investigate this incident. If it needs permission to repair the record, its plan will appear here."
          : "Simulate a successful payment with a missing student record. Then run the agent and review its proposed repair here."}</p>
        {error && <Notice>{error}</Notice>}
        {secured.data && !secured.data.provider ? <Notice>{providerMessage(secured.data.providerIssue)}</Notice>
          : incident ? <button className="btn primary" type="button" disabled={!!busy} onClick={() => void recover()}>
            <Activity size={16} />{busy ? "Starting…" : "Investigate and Recover"}</button>
          : injected ? <div role="status" className="button-row">Checking for incidents… <button className="btn small" onClick={publicData.refresh}>Refresh</button></div>
          : <form onSubmit={inject}><button className="btn primary" disabled={!!busy}><Zap size={16} />{busy ? "Injecting…" : "Inject failure"}</button></form>}
      </div>
      <div className="case-map">
        <header><h2>{incident ? "Detected incident" : "Missing downstream record"}</h2><small className="mono">{workflow.subject.reference}</small></header>
        <WorkflowMap group={group} workflow={workflow} target={incident ? undefined : actualStep} />
        {incident && <div className="case-caption" role="status">{incident.observed}</div>}
      </div>
    </section>;
  }
  return <>
    {resetId && resetId === workflow?.id && <Notice success>Workflow reset. You can inject a new failure.</Notice>}
    {error && <Notice>{error}</Notice>}
    {publicData.error && <Notice retry={publicData.refresh}>{publicData.error}</Notice>}
    {secured.data && !secured.data.provider && <Notice>{providerMessage(secured.data.providerIssue)}</Notice>}
    {!group ? !publicData.error && <Loading /> : <div className="chaos-grid simulator">
      <form onSubmit={inject}>
        <Panel title="Configure a failure" className="setup-panel" description="Keep the defaults to try the suggested example.">
          <div className="content-stack setup">
            <div className="form-grid">
              <label className="field">Environment<select value={group.environment.id} onChange={(event) => chooseWorkflow(event.target.value)}>
                {groups.map((item) => <option key={item.environment.id} value={item.environment.id}>{item.environment.name}</option>)}
              </select></label>
              <label className="field">Workflow<select value={workflow?.id || ""} disabled={!workflow} onChange={(event) => chooseWorkflow(group.environment.id, event.target.value)}>
                {group.workflows.map((item) => <option key={item.id} value={item.id}>{item.subject.reference}</option>)}
              </select></label>
            </div>
            <fieldset className="fault-fieldset"><legend>Failure scenario</legend>
              <button className="btn small random-button" type="button" onClick={() => {
                const choices = faultOptions.filter((item) => item[0] !== fault);
                chooseFault(choices[Math.floor(Math.random() * choices.length)][0]);
              }}><Shuffle size={15} />Randomize</button>
              <div className="fault-options">{faultOptions.map(([id, name]) => <label key={id} className={`fault-option ${fault === id ? "selected" : ""}`}>
                <input type="radio" name="fault" value={id} checked={fault === id} onChange={() => chooseFault(id)} /><span>{name}</span>
              </label>)}</div>
            </fieldset>
            <label className="field">Target step<select value={target} onChange={(event) => { setTarget(event.target.value); setInjected(""); }} disabled={targetOptions.length === 1}>
              <option value="">{actualStep ? `Default · ${label(fault === "failed_notification" ? steps.at(-1)?.id ?? "" : steps[2]?.id ?? "")}` : "Default step"}</option>
              {targetOptions.map((step) => <option key={step.id} value={step.id}>{label(step.id)}</option>)}
            </select></label>
            <div className="button-row setup-actions"><button type="submit" disabled={!workflow || !!busy} className={incident ? "btn" : "btn primary"}><Zap size={16} />{busy === "inject" ? "Injecting…" : "Inject failure"}</button>
              {workflow && <OperatorControls key={workflow.id} workflow={workflow} disabled={!!busy}
                onReset={() => { setError(""); setInjected(""); setResetId(workflow.id); }} />}
              {!token && <span className="muted small-text">Operator access is required.</span>}</div>
          </div>
        </Panel>
      </form>
      <div className="content-stack flush lab-side">
        <section className="case-map panel">
          <header><h2>{group.environment.name} workflow</h2><small className="mono">{workflow?.subject.reference}</small></header>
          {workflow && <WorkflowMap group={group} workflow={workflow} target={injected ? undefined : actualStep} />}
          <div aria-live="polite" className="case-caption">
            <strong>{injected ? "Simulated failure" : "Scenario"} · {scenario?.[1]}</strong>
            <p>{fault === "missing_record" && group.environment.id === "education" && !target
              ? "The payment succeeds, but the student record is missing. The agent needs your approval to restore it."
              : scenario?.[2]}</p>
          </div>
        </section>
        <div ref={nextStep} tabIndex={-1} className="next-step">
        <Panel title="Run the agent" className="agent-start">
          <div className="content-stack">
            {injected === workflow?.id && <Notice success>Failure injected. The backend has evaluated the workflow.</Notice>}
            {incident ? <div className="find-incident"><Badge tone="red">{incidents.length} open {incidents.length === 1 ? "incident" : "incidents"}</Badge><p>{incident.observed}</p></div>
              : <p className="muted">{injected ? "No open incident has been loaded for this workflow. Refresh to check again." : "Inject a failure to unlock the investigation."}</p>}
            <button className="btn primary recovery-cta" disabled={!incident || !!busy} onClick={() => void recover()}><Activity size={16} />{busy === "recover" ? "Starting…" : "Investigate and Recover"}<ArrowRight size={15} /></button>
            {injected && !incident && <button className="btn small" onClick={refresh}>Refresh incidents</button>}
          </div>
        </Panel>
        </div>
      </div>
    </div>}
  </>;
}

function ReviewCard({ item }: { item: Summary }) {
  const navigate = useNavigate();
  const { token } = useConsole();
  const load = useCallback((signal: AbortSignal) => request<Run>(`${recovery}/${item.id}`, { token, signal }), [item.id, token]);
  const detail = useResource(load);
  const run = detail.data;
  return <Panel title={item.workflow_reference} description={`${label(item.environment)} · Run ${shortId(item.id)}`}
    action={<Badge tone="amber">Human approval</Badge>}>
    {detail.error && <Notice retry={detail.refresh}>{detail.error}</Notice>}
    {!run && !detail.error && <Loading>Loading action plan…</Loading>}
    {run?.diagnostic && <div className="run-observation"><p>{run.diagnostic.root_cause_hypothesis}</p><small>Incident {shortId(run.incident_id)}</small></div>}
    {run?.plan && <PlanActions plan={run.plan} />}
    {run?.status === "awaiting_approval" && <ApprovalControls key={run.plan?.id} run={run} onDecision={() => navigate(`/investigations/${item.id}?incident=${item.incident_id}`)} />}
    <div className="panel-footer"><Link className="text-link" to={`/investigations/${item.id}?incident=${item.incident_id}`}>Open investigation <ArrowRight size={15} /></Link></div>
  </Panel>;
}

export function ApprovalCenter() {
  const { token, secured } = useConsole();
  const runs = secured.data?.runs ?? [];
  const pending = runs.filter((item) => item.status === "awaiting_approval");
  const working = runs.some((item) => item.status === "running" || item.status === "queued");
  const refresh = secured.refresh;
  useEffect(() => {
    if (!token) return;
    refresh();
  }, [token, refresh]);
  useEffect(() => {
    if (!working || !token) return;
    const timer = window.setInterval(() => { if (!document.hidden) refresh(); }, 3000);
    return () => window.clearInterval(timer);
  }, [working, token, refresh]);
  return <>
    <PageHeading title="Approvals" description={pending.length
      ? "Review each proposed change. Approve the plan to continue or reject it to stop the repair."
      : working ? "The agent is working. Plans that need permission will appear here."
      : "Only sensitive repairs and changes above the automatic limit need your approval."}
      actions={secured.data && <><Badge tone={pending.length ? "amber" : "muted"}>{pending.length} pending</Badge>
        <button className="btn small" onClick={refresh}><RefreshCw size={14} />Refresh</button></>} />
    {!token ? <Panel title="Pending approvals"><OperatorGate /></Panel> :
      secured.error ? <Notice retry={refresh}>{secured.error}</Notice> :
      !secured.data ? <Loading /> :
      pending.length ? pending.map((item) => <ReviewCard key={item.id} item={item} />) :
      working ? <Panel title="Investigation in progress"><Loading>Checking for a plan to review…</Loading></Panel> :
      <SingleFailure approvalDemo />}
    {token && runs.length > 0 && <Panel title="Recent investigations" description="Open a run to see its decisions and verification results."
      action={<Link className="text-link" to="/investigations">View all <ArrowRight size={14} /></Link>}>
      <div className="list-rows">{runs.slice(0, 5).map((item) => <Link key={item.id} to={`/investigations/${item.id}?incident=${item.incident_id}`}>
        <span className="icon-box tone-cyan"><Activity size={16} /></span>
        <span><strong>{item.workflow_reference}</strong><small>{label(item.environment)} · {shortId(item.id)}</small></span>
        <RunBadge status={item.status} verified={item.verified} /><ArrowRight size={15} />
      </Link>)}</div>
    </Panel>}
  </>;
}

export function AuditHistory() {
  const { token, publicData } = useConsole();
  const [filter, setFilter] = useState("");
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "incidents";
  const setTab = (value: string) => { setParams({ tab: value }); setFilter(""); };
  const loadActions = useCallback((signal: AbortSignal) => request<OperatorAction[]>("/environments/operator-actions", { token, signal }), [token]);
  const actions = useResource(token && tab === "operator" ? loadActions : undefined, 15_000);
  const load = useCallback((signal: AbortSignal) => request<ToolAudit[]>(recovery + "/audit?limit=250", { token, signal }), [token]);
  const history = useResource(token && tab === "tools" ? load : undefined, 12_000);
  const groups = publicData.data ?? [];
  const names = Object.fromEntries(groups.map((group) => [group.environment.id, group.environment.name]));
  const references = Object.fromEntries(groups.flatMap((group) => group.workflows.map((flow) => [flow.id, String(flow.subject.reference)])));
  const matches = (...fields: (string | null | undefined)[]) =>
    fields.some((field) => field?.toLowerCase().replaceAll("_", " ").includes(filter.trim().toLowerCase()));
  const incidents = groups.flatMap((group) => group.incidents).filter((incident) =>
    matches(incident.id, names[incident.environment], references[incident.workflow_id], incident.observed, incident.rule_id, incident.step, incident.severity, incident.status),
  ).sort((left, right) => right.created_at.localeCompare(left.created_at));
  const decisions = (actions.data ?? []).filter((item) =>
    matches(item.action, item.environment, references[item.workflow_id], item.reason, item.incident_id, item.step, item.rule_id));
  const tools = (history.data ?? []).filter((item) => matches(item.run_id, names[item.environment], item.summary, item.tool));
  return <>
    <PageHeading title="History" description="Find incidents, manual decisions and the tools the agent used." />
    <div className="audit-filter panel"><div className="segmented" aria-label="History view">
      <button type="button" aria-pressed={tab === "incidents"} onClick={() => setTab("incidents")}>Incidents</button>
      <button type="button" aria-pressed={tab === "tools"} onClick={() => setTab("tools")}>Tool activity</button>
      <button type="button" aria-pressed={tab === "operator"} onClick={() => setTab("operator")}>Operator actions</button>
    </div><label className="search-field"><Search size={17} aria-hidden="true" /><input aria-label="Search history" value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Search history…" /></label></div>
    {tab === "operator" ? <Panel title="Operator history" description="Last 250 incident closures and workflow resets. Neither counts as a verified recovery.">
      {!token ? <OperatorGate /> : actions.error ? <Notice retry={actions.refresh}>{actions.error}</Notice> : !actions.data ? <Loading /> :
        decisions.length ? <div className="content-stack">{decisions.map((item) =>
          <article key={item.id} className="action-card operator-record">
            <div className="action-heading">
              <strong>{item.action === "incident_closed" ? "Closed without resolution" : "Workflow reset"}</strong>
              <time dateTime={item.created_at}>{timestamp(item.created_at)}</time>
            </div>
            <small>{label(item.environment)} · {references[item.workflow_id] || shortId(item.workflow_id)}
              {item.incident_id && " · Incident " + shortId(item.incident_id)}{item.step && " · " + label(item.step)}
              {item.rule_id && " · " + label(item.rule_id)}</small>
            <p>{item.reason}</p>
          </article>)}</div> :
          <Empty icon={History} title={filter ? "No matching actions" : "No operator actions yet"} description="Closures and individual resets appear here." />}
    </Panel> : tab !== "tools" ? <Panel title="Incident history" description="Open, resolved and manually closed incidents">
      {publicData.error && <Notice retry={publicData.refresh}>{publicData.error}</Notice>}
      {!publicData.data ? !publicData.error && <Loading /> : incidents.length ?
        <IncidentTable incidents={incidents} references={references} names={names} /> :
        <Empty icon={History} title={filter ? "No matching incidents" : "No incident history"} description={filter ? "Try a workflow reference, environment, or severity." : "Incidents appear when a workflow breaks a rule."} />}
    </Panel> : <Panel title="Tool activity" description="Up to 250 recent tool calls and requests for human help">
      {!token ? <OperatorGate /> : history.error ? <Notice retry={history.refresh}>{history.error}</Notice> : !history.data ? <Loading /> :
        tools.length ? <div className="table-wrap"><table className="responsive-table" role="table"><thead role="rowgroup"><tr role="row"><th scope="col">Tool</th><th scope="col">Environment</th><th scope="col">Result</th><th scope="col">Time</th></tr></thead>
          <tbody role="rowgroup">{tools.map((item) => <tr key={item.id} role="row"><td role="cell"><Link className="table-link" to={`/investigations/${item.run_id}`}>{item.tool ? label(item.tool) : "Tool activity"}</Link></td>
            <td role="cell" data-label="Environment">{names[item.environment] || label(item.environment)}</td><td role="cell" data-label="Result">{item.summary}</td><td role="cell" data-label="Time">{timestamp(item.created_at)}</td></tr>)}</tbody>
        </table></div> : <Empty icon={History} title={filter ? "No matching tools" : "No tool calls recorded"} description="Tool calls are added when a recovery run investigates or updates a workflow." />}
    </Panel>}
  </>;
}

export function RecoveryMemory() {
  const { token, secured } = useConsole();
  const loadCases = useCallback((signal: AbortSignal) => request<MemoryCase[]>(recovery + "/memory", { token, signal }), [token]);
  const cases = useResource(token ? loadCases : undefined, 12_000);
  const data = secured.data?.analytics;
  const outcomes = (data?.verified_recoveries ?? 0) + (data?.escalated_runs ?? 0);
  return <>
    <PageHeading title="Recovery insights" description="See which repairs passed verification and what the agent can learn from earlier cases." />
    {!token ? <Panel title="Recovery insights"><OperatorGate /></Panel> : secured.error ? <Notice retry={secured.refresh}>{secured.error}</Notice> :
      !data ? <Loading /> : <>
        <div className="metric-grid">
          <Metric title="Recorded runs" value={data.total_runs} note="All saved investigations" icon={ListChecks} tone="cyan" />
          <Metric title="Verified recoveries" value={data.verified_recoveries} note="Independent verification passed" icon={CircleCheck} tone="green" />
          <Metric title="Escalated runs" value={data.escalated_runs} note="Unresolved cases handed off" icon={TriangleAlert} tone="red" />
          <Metric title="Verified outcome rate" value={outcomes ? `${Math.round(data.verified_recoveries / outcomes * 100)}%` : "—"}
            note="Share of verified and escalated runs that passed" icon={Activity} tone="cyan" />
        </div>
        <Panel title="Stored recovery patterns" description="Actions independently verified in prior recovery runs">
          {data.patterns.length ? <div className="table-wrap"><table className="responsive-table" role="table"><thead role="rowgroup"><tr role="row"><th scope="col">Recovery action</th><th scope="col">Environment</th><th scope="col">Affected step</th><th scope="col">Verified uses</th></tr></thead>
            <tbody role="rowgroup">{data.patterns.map((item) => <tr role="row" key={`${item.environment}:${item.tool}:${item.step}`}><td role="cell">{label(item.tool)}</td><td role="cell" data-label="Environment">{label(item.environment)}</td><td role="cell" data-label="Affected step">{label(item.step)}</td>
              <td role="cell" data-label="Verified uses"><Badge tone="green">{item.verified_runs}</Badge></td></tr>)}</tbody></table></div>
            : <Empty icon={BookOpen} title="No verified patterns yet" description="Actions appear here after the backend independently verifies a recovery." />}
        </Panel>
        <Panel title="Verified cases" description="Replay successful repairs and inspect the evidence">
          {cases.error ? <Notice retry={cases.refresh}>{cases.error}</Notice> : !cases.data ? <Loading /> :
            cases.data.length ? <div className="content-stack">{cases.data.map((item) => <article className="action-card challenge-case" key={item.run_id}>
              <div className="action-heading"><div><strong>{label(item.step)} · {label(item.environment)}</strong><span className="mono">{label(item.rule_id)}</span></div>
                <Badge tone="green">Verified</Badge></div>
              <p className="muted small-text">{item.historical_hypothesis}</p>
              <div className="button-row">{item.evidence_patterns.map((pattern) => <Badge key={pattern} dot={false}>{label(pattern.replace(":", " · "))}</Badge>)}</div>
              <Link className="text-link" to={`/investigations/${item.run_id}/replay`}>Replay verified case <ArrowRight size={14} /></Link>
            </article>)}</div> : <Empty icon={BookOpen} title="No verified cases" description="Verified diagnoses and evidence patterns will appear after a successful recovery." />}
        </Panel>
      </>}
  </>;
}
