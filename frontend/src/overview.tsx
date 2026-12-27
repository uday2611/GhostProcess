import {
  Activity, ArrowRight, ArrowUpRight, CircleCheck, CircleHelp, FlaskConical, GraduationCap,
  Layers3, RefreshCw, Server, ShieldAlert, ShoppingBag, TriangleAlert, Users,
} from "lucide-react";
import { useCallback, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { environmentPath, type EnvironmentData, label, request, timestamp, type Workflow, type WorkflowEvent } from "./api";
import { useConsole, useResource } from "./console";
import { ModelStage, workflowModels } from "./ModelStage";
import { OperatorControls } from "./OperatorControls";
import { WorkflowMap, Badge, Empty, IncidentTable, Loading, Metric, Notice, OperatorGate, PageHeading, Panel, RunBadge } from "./ui";

const environmentIcons = { education: GraduationCap, "e-commerce": ShoppingBag, recruitment: Users };

export function CommandCenter() {
  const { publicData, secured, refresh, token } = useConsole();
  const [severity, setSeverity] = useState("all");
  const groups = publicData.data ?? [];
  const [selected, selectEnvironment] = useState("education");
  const current = groups.find((group) => group.environment.id === selected) ?? groups[0];
  const focus = current?.workflows.find((flow) => flow.status === "stalled") ?? current?.workflows[0];
  const incidents = groups.flatMap((group) => group.incidents).filter((incident) => incident.status === "open")
    .sort((left, right) => right.created_at.localeCompare(left.created_at));
  const workflows = groups.flatMap((group) => group.workflows);
  const healthy = workflows.filter((flow) => flow.status === "complete").length;
  const analytics = secured.data?.analytics;
  const shown = severity === "all" ? incidents : incidents.filter((incident) => incident.severity === severity);
  const references = Object.fromEntries(workflows.map((flow) => [flow.id, String(flow.subject.reference)]));
  const names = Object.fromEntries(groups.map((group) => [group.environment.id, group.environment.name]));

  return <>
    <PageHeading title="Command Center" description="Select an environment to inspect its workflow or run a simulation."
      actions={<><button className="btn" onClick={refresh}><RefreshCw size={15} aria-hidden="true" />Refresh</button>
        <Link className="btn primary" to={"/chaos-lab?environment=" + (current?.environment.id ?? "education")}><FlaskConical size={16} />Run simulation <ArrowRight size={16} /></Link></>} />
    {publicData.error && <Notice retry={refresh}>{publicData.error}</Notice>}
    {token && secured.error && secured.error !== publicData.error && <Notice retry={secured.refresh}>{secured.error}</Notice>}
    <div className="metric-grid">
      <Metric title="Open incidents" value={publicData.data ? incidents.length : "—"} note={publicData.data ? `${incidents.filter((item) => item.severity === "high").length} high severity` : "Waiting for incident data"} icon={ShieldAlert} tone="red" />
      <Metric title="Healthy workflows" value={publicData.data ? <>{healthy}<span className="metric-denominator"> / {workflows.length}</span></> : "—"}
        note={publicData.data ? `Across ${groups.length} simulated environments` : "Waiting for workflow data"} icon={Layers3} tone="cyan" />
      <Metric title="Active investigations" value={analytics?.active_investigations ?? "—"}
        note={analytics ? `${analytics.awaiting_approval} awaiting approval` : "Connect to see results"} icon={Activity} tone="cyan" />
      <Metric title="Verified recoveries" value={analytics?.verified_recoveries ?? "—"}
        note={analytics ? "Passed independent checks" : "Connect to see results"} icon={CircleCheck} tone="green" />
    </div>
    <section className="monitor panel">
      <div className="source-list">
        <h2>Environments</h2>
        {groups.map(({environment, workflows, incidents}) => {
          const Icon = environmentIcons[environment.id as keyof typeof environmentIcons] ?? Layers3;
          const open = incidents.filter((incident) => incident.status === "open").length;
          return <button key={environment.id} aria-pressed={current?.environment.id === environment.id}
            onClick={() => selectEnvironment(environment.id)}>
            <Icon size={19} /><span>{environment.name}</span>
            <small className={open ? "tone-red" : ""}>{open ? open + " open" : workflows.length + " workflows"}</small>
          </button>;
        })}
      </div>
      <div className="monitor-detail">
        {current && focus ? <>
          <header><div><h2>{current.environment.name} workflow</h2><small className="mono">{focus.subject.reference}</small></div>
            <Link className="text-link" to={`/workflows?environment=${current.environment.id}&workflow=${focus.id}`}>Inspect steps <ArrowUpRight size={15}/></Link></header>
          <WorkflowMap group={current} workflow={focus} />
        </> : publicData.loading ? <Loading /> : <Empty title="No workflows available" description="Check the simulation connection." />}
      </div>
    </section>
    <div className="dashboard-grid">
      <Panel title="Incident queue" description="Choose an incident to investigate what went wrong"
      action={<select className="compact-select" aria-label="Filter incident severity" value={severity} onChange={(event) => setSeverity(event.target.value)}>
        <option value="all">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
      </select>}>
      {!publicData.data ? (publicData.error ? null : <Loading />) : shown.length
        ? <IncidentTable incidents={shown} references={references} names={names} />
        : <Empty icon={incidents.length ? ShieldAlert : CircleCheck} title={incidents.length ? "No incidents at this severity" : "No open incidents"}
            description={incidents.length ? "Choose another severity to view more results." : "New issues appear here when a workflow stalls."} action={!incidents.length && <Link to="/chaos-lab?environment=education" className="text-link">Try the Education example <ArrowRight size={14} /></Link>} />}
    </Panel>
      <Panel title="Needs attention" description="Decisions and handoffs"
        action={<span className="small-panel-icon"><Activity size={17} aria-hidden="true" /></span>}>
        {!token ? <OperatorGate /> : !secured.data && !secured.error ? <Loading /> : <>
          <div className="oversight">
            <Link to="/approvals"><span className="icon-box tone-amber"><CircleHelp size={17} /></span><span><strong>Pending approvals</strong><small>Actions that need a human decision</small></span><b className="mono">{analytics?.awaiting_approval ?? "—"}</b><ArrowRight size={14} /></Link>
            <Link to="/audit"><span className="icon-box tone-red"><TriangleAlert size={17} /></span><span><strong>Escalated runs</strong><small>Cases handed off for review</small></span><b className="mono">{analytics?.escalated_runs ?? "—"}</b><ArrowRight size={14} /></Link>
          </div>
          {secured.data?.runs[0] && <Link className="latest-run" to={`/investigations/${secured.data.runs[0].id}`}>
            <span>Latest run <strong>{secured.data.runs[0].workflow_reference}</strong></span>
            <RunBadge status={secured.data.runs[0].status} verified={secured.data.runs[0].verified} />
          </Link>}
        </>}
      </Panel>
    </div>
  </>;
}

function WorkflowDetail({ group, workflow }: { group: EnvironmentData; workflow: Workflow }) {
  const { environment, incidents, services } = group;
  const loadEvents = useCallback((signal: AbortSignal) => request<WorkflowEvent[]>(
    `${environmentPath(environment.id)}/events?workflow_id=${workflow.id}`, { signal },
  ), [environment.id, workflow.id]);
  const events = useResource(loadEvents, 10_000);
  const open = incidents.filter((incident) => incident.workflow_id === workflow.id && incident.status === "open");
  const kind = workflowModels(environment.id, environment.steps.map(step =>
    open.some(issue => issue.step === step.id)
    || workflow.records.some(item => item.step === step.id && item.status === "failed")
    || services.some(item => item.service === step.service && item.status === "unavailable")
  ));
  return <>
    <Panel title="Workflow steps" description={String(workflow.subject.reference)}
      action={<Badge tone={workflow.status === "complete" ? "green" : "red"}>{workflow.status === "complete" ? "Workflow complete" : "Workflow stalled"}</Badge>}>
      <div className="model-map"><ModelStage key={kind} kind={kind} />
      <ol className="pipeline">{environment.steps.map((step) => {
        const record = workflow.records.find((item) => item.step === step.id);
        const incident = open.find((item) => item.step === step.id);
        const unavailable = services.some((item) => item.service === step.service && item.status === "unavailable");
        const tone = incident || record?.status === "failed" ? "red" : unavailable || record?.status === "pending" ? "amber" : record ? "green" : "muted";
        return <li className={`pipeline-step tone-${tone}`} key={step.id}>
          <span className={`icon-box tone-${tone}`}><Server size={17} aria-hidden="true" /></span>
          <strong>{label(step.id)}</strong><span>{label(step.service)}</span>
          <Badge tone={tone}>{incident ? "Inconsistent" : record ? label(record.status) : "No record"}</Badge>
          {unavailable && <small className="tone-amber">Service unavailable</small>}
          {incident && <Link className="text-link" to={`/investigations?incident=${incident.id}`}>Inspect <ArrowUpRight size={14} /></Link>}
        </li>;
      })}</ol></div>
    </Panel>
    {open.length > 0 && <Panel title="Inconsistencies" description="What happened and what should have happened">
      <div className="content-stack">{open.map((incident) => <div key={incident.id} className="finding">
        <TriangleAlert size={17} className="tone-red" aria-hidden="true" /><div><strong>{label(incident.step)} · {label(incident.rule_id)}</strong><p>{incident.observed}</p><small>{incident.expected}</small></div>
        <Link className="text-link" to={`/investigations?incident=${incident.id}`}>Investigate <ArrowRight size={14} /></Link></div>)}</div>
    </Panel>}
    <div className="detail-grid">
      <Panel title="Transition events" description="Messages in the order they arrived">
        {events.error && <Notice retry={events.refresh}>{events.error}</Notice>}
        {!events.data ? !events.error && <Loading /> : events.data.length ? <div className="table-wrap"><table className="responsive-table" role="table">
          <thead role="rowgroup"><tr role="row"><th scope="col">Event</th><th scope="col">Outcome</th><th scope="col">Time</th></tr></thead>
          <tbody role="rowgroup">{events.data.map((event) => <tr key={event.sequence} role="row"><td role="cell">{label(event.step)}<span className="table-secondary mono">#{event.sequence}</span></td>
            <td role="cell" data-label="Outcome"><Badge tone={event.outcome === "accepted" ? "cyan" : event.outcome === "ignored" ? "amber" : "red"}>{label(event.outcome)}</Badge></td><td role="cell" data-label="Time">{timestamp(event.occurred_at)}</td></tr>)}</tbody>
        </table></div> : <Empty title="No observed events" description="Delivered workflow events will be listed here." />}
      </Panel>
      <Panel title="Service records" description="Open a service to see its saved data">
        {workflow.records.length ? <div className="content-stack">{workflow.records.map((record) => <details className="disclosure" key={record.step}>
          <summary><span>{label(record.service)}</span><Badge tone={record.status === "complete" ? "green" : "amber"}>{label(record.status)}</Badge></summary>
          <dl>{Object.entries(record.data).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{value}</dd></div>)}</dl>
        </details>)}</div> : <Empty title="No service records" description="Data will appear when a service writes a record." />}
      </Panel>
    </div>
  </>;
}

export function WorkflowExplorer() {
  const { publicData } = useConsole();
  const [params, setParams] = useSearchParams();
  const groups = publicData.data ?? [];
  const group = groups.find((item) => item.environment.id === params.get("environment")) || groups[0];
  const workflow = group?.workflows.find((item) => item.id === params.get("workflow")) || group?.workflows[0];
  return <>
    <PageHeading title="Workflows" description="Choose a workflow to see which steps finished and where it got stuck." />
    {publicData.error && <Notice retry={publicData.refresh}>{publicData.error}</Notice>}
    {!group ? !publicData.error && <Loading /> : <>
      <div className="filter-bar panel">
        <label className="field">Environment<select value={group.environment.id} onChange={(event) => setParams({ environment: event.target.value })}>
          {groups.map((item) => <option key={item.environment.id} value={item.environment.id}>{item.environment.name}</option>)}
        </select></label>
        <label className="field">Workflow<select value={workflow?.id || ""} disabled={!workflow} onChange={(event) => setParams({ environment: group.environment.id, workflow: event.target.value })}>
          {group.workflows.map((item) => <option key={item.id} value={item.id}>{item.subject.reference}</option>)}
        </select></label>
        {workflow && <OperatorControls key={workflow.id} workflow={workflow} />}
      </div>
      {workflow ? <WorkflowDetail key={workflow.id} group={group} workflow={workflow} /> :
        <Empty title="No workflows available" description="This environment does not have a seeded workflow." />}
    </>}
  </>;
}
