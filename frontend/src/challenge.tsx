import { Activity, ArrowRight, FlaskConical, RotateCcw, Shuffle } from "lucide-react";
import { type FormEvent, useCallback, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { type Challenge, environmentPath, label, providerMessage, recovery, request, type Run, shortId } from "./api";
import { useConsole, useResource } from "./console";
import { Badge, Empty, Loading, Notice, Panel, RunBadge } from "./ui";

export function ChallengeLab() {
  const { publicData, secured, token, connect, refresh } = useConsole();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [seed, setSeed] = useState("");
  const [created, setCreated] = useState<Challenge>();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const groups = publicData.data ?? [];
  const group = groups.find((item) => item.environment.id === params.get("environment")) || groups[0];
  const id = group?.environment.id;
  const challengeId = params.get("challenge");
  const load = useCallback((signal: AbortSignal) => request<Challenge>(
    `${environmentPath(id!)}/challenges/${challengeId}`, { token, signal },
  ), [id, challengeId, token]);
  const saved = useResource(id && challengeId && token ? load : undefined);
  const challenge = [created, saved.data].find((item) => item?.id === challengeId && item?.environment === id);

  async function generate(event: FormEvent) {
    event.preventDefault();
    if (!id) return;
    if (!token) { connect(); return; }
    setBusy("generate");
    setError("");
    try {
      const result = await request<Challenge>(`${environmentPath(id)}/challenges`, {
        token, body: seed === "" ? {} : { seed: Number(seed) },
      });
      setCreated(result);
      setParams({ mode: "challenge", environment: id, challenge: result.id });
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not generate the challenge.");
    } finally { setBusy(""); }
  }

  async function reset() {
    if (!id) return;
    if (!token) { connect(); return; }
    if (!window.confirm(`Restore ${group?.environment.name} sample data and clear this environment's simulation incidents?`)) return;
    setBusy("reset");
    setError("");
    try {
      await request(`${environmentPath(id)}/reset`, { token, body: {} });
      setCreated(undefined);
      setParams({ mode: "challenge", environment: id });
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reset the environment.");
    } finally { setBusy(""); }
  }

  async function recover(incidentId: string) {
    if (!token) { connect(); return; }
    setBusy(incidentId);
    setError("");
    try {
      const run = await request<Run>(recovery, { token, body: { incident_id: incidentId } });
      refresh();
      navigate(`/investigations/${run.id}?incident=${incidentId}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start the investigation.");
    } finally { setBusy(""); }
  }
  return <>
    {error && <Notice>{error}</Notice>}
    {publicData.error && <Notice retry={publicData.refresh}>{publicData.error}</Notice>}
    {secured.data && !secured.data.provider && <Notice>{providerMessage(secured.data.providerIssue)}</Notice>}
    {!group ? !publicData.error && <Loading /> : <div className="chaos-grid">
      <form onSubmit={generate}><Panel title="Create a challenge" description="Introduce multiple failures. The agent must find the causes using only the workflow data.">
        <div className="content-stack">
          <label className="field">Environment<select value={id} onChange={(event) => {
            setParams({ mode: "challenge", environment: event.target.value }); setError("");
          }}>{groups.map((item) => <option key={item.environment.id} value={item.environment.id}>{item.environment.name}</option>)}</select></label>
          <label className="field">Seed (optional)<input type="number" min="0" max="2147483647" step="1" value={seed}
            placeholder="Generate a random seed" onChange={(event) => setSeed(event.target.value)} /></label>
          <p className="muted">Leave this blank for a random challenge. Enter the same number after a reset to repeat it.</p>
          <div className="button-row"><button type="submit" className="btn primary" disabled={!!busy || !!challenge}>
            <Shuffle size={16} />{busy === "generate" ? "Generating…" : "Generate challenge"}</button>
            <button type="button" className="btn" disabled={!!busy} onClick={() => void reset()}><RotateCcw size={15} />{busy === "reset" ? "Resetting…" : "Reset environment"}</button>
          </div>
        </div>
      </Panel></form>
      <Panel title="Challenge workflows" description={challenge ? `Challenge ${shortId(challenge.id)} · Observed incidents` : "Review the affected workflows and follow their recovery runs."}
        action={<Badge tone="amber" dot={false}>Blind challenge</Badge>}>
        {challengeId && saved.error && <Notice retry={saved.refresh}>{saved.error}</Notice>}
        {challenge ? <div className="content-stack">{challenge.workflow_ids.map((workflowId) => {
          const workflow = group.workflows.find((row) => row.id === workflowId);
          const incidents = group.incidents.filter((item) => item.workflow_id === workflowId && item.status === "open");
          const incident = incidents.find((item) => item.rule_id !== "expected_progress") ?? incidents[0];
          const run = secured.data?.runs.find((item) => item.workflow_id === workflowId &&
            group.incidents.some((row) => row.id === item.incident_id));
          const hasActiveRun = run && ["queued", "running", "awaiting_approval"].includes(run.status);
          return <section key={workflowId} className="action-card challenge-case">
            <div className="action-heading"><div><strong>{workflow?.subject.reference || shortId(workflowId)}</strong>
              <span className="mono">{incidents.length} open {incidents.length === 1 ? "incident" : "incidents"}</span></div>
              {run && <RunBadge status={run.status} verified={run.verified} />}</div>
            {incidents.length > 0 && <ul>{incidents.map((item) => <li key={item.id}><Link className="text-link" to={`/investigations?incident=${item.id}`}>{label(item.rule_id)} · {label(item.step)}</Link></li>)}</ul>}
            <div className="button-row">
              {incident && !hasActiveRun && <button className="btn primary small" disabled={!!busy} onClick={() => void recover(incident.id)}><Activity size={15} />Investigate and Recover</button>}
              {run && <Link className="btn small" to={`/investigations/${run.id}?incident=${run.incident_id}`}>View investigation <ArrowRight size={14} /></Link>}
            </div>
          </section>;
        })}</div> : challengeId && token && !saved.error ? <Loading /> :
          <Empty icon={FlaskConical} title="No challenge selected" description="Generate a challenge to see the affected workflows and their detected incidents." />}
      </Panel>
    </div>}
  </>;
}
