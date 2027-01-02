import type { LucideIcon } from "lucide-react";
import { CreditCard, Database, FileText, Mail, Send, TriangleAlert, Crosshair, ShoppingBag, ClipboardList, ClipboardCheck, CircleX, Undo2, AlertCircle, ArrowRight, CircleCheck, Inbox, KeyRound, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { type EnvironmentData, type Workflow, type Incident, label, type Status, shortId, timestamp } from "./api";
import { ModelStage, workflowModels } from "./ModelStage";
import { useConsole } from "./console";

export type Tone = "cyan" | "amber" | "red" | "green" | "muted";

export function Badge({ children, tone = "muted", dot = true }: { children: ReactNode; tone?: Tone; dot?: boolean }) {
  return <span className={`badge tone-${tone}`}>{dot && <span className="status-dot" aria-hidden="true" />}{children}</span>;
}

export function RunBadge({ status, verified }: { status: Status; verified: boolean }) {
  if (status === "recovered" && verified) return <Badge tone="green">Verified recovery</Badge>;
  if (status === "awaiting_approval") return <Badge tone="amber">Awaiting approval</Badge>;
  if (status === "running" || status === "queued") return <Badge tone="cyan">{status === "running" ? "Investigating" : "Queued"}</Badge>;
  if (status === "escalated") return <Badge tone="red">Escalated</Badge>;
  return <Badge>{status === "recovered" ? "Verification unavailable" : label(status)}</Badge>;
}

export function PageHeading({ title, description, actions }: { title: string; description: string; actions?: ReactNode }) {
  const [first, ...rest] = title.split(" ");
  return <header className="page-heading"><div><h1>{first}{rest.length > 0 && <> <em>{rest.join(" ")}</em></>}</h1><p>{description}</p></div>{actions && <div className="page-actions">{actions}</div>}</header>;
}

export function Panel({ title, description, action, children, className = "" }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={`panel ${className}`}><header className="panel-heading">
    <div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}
  </header>{children}</section>;
}

export function Metric({ title, value, note, icon: Icon, tone }: {
  title: string; value: ReactNode; note: string; icon: LucideIcon; tone: Tone;
}) {
  return <section className="metric panel"><div className="metric-top"><span>{title}</span><span className={`icon-box tone-${tone}`}><Icon size={17} aria-hidden="true" /></span></div>
    <strong>{value}</strong><span className="metric-note">{note}</span>
  </section>;
}

export function Empty({ title, description, action, icon: Icon = Inbox }: {
  title: string; description: string; action?: ReactNode; icon?: LucideIcon;
}) {
  return <div className="empty"><span className="empty-icon"><Icon size={21} aria-hidden="true" /></span><strong>{title}</strong><p>{description}</p>{action}</div>;
}

export function Loading({ children = "Loading data…" }: { children?: ReactNode }) {
  return <div className="inline-state" role="status"><LoaderCircle className="spin" size={17} aria-hidden="true" />{children}</div>;
}

export function Notice({ children, retry, success = false }: { children: ReactNode; retry?: () => void; success?: boolean }) {
  const Icon = success ? CircleCheck : AlertCircle;
  return <div className={`notice tone-${success ? "green" : "amber"}`} role={success ? "status" : "alert"}><Icon size={17} aria-hidden="true" /><div>{children}</div>
    {retry && <button type="button" className="btn small" onClick={retry}>Retry</button>}</div>;
}

export function OperatorGate() {
  const { connect } = useConsole();
  return <Empty icon={KeyRound} title="Operator access required" description="Connect an operator token to access recovery runs and controls."
    action={<button className="btn small" type="button" onClick={connect}>Connect operator <ArrowRight size={14} /></button>} />;
}

export function IncidentTable({ incidents, references, names }: { incidents: Incident[]; references: Record<string, string>; names: Record<string, string> }) {
  return <div className="table-wrap"><table className="responsive-table" role="table"><thead role="rowgroup"><tr role="row"><th scope="col">Incident</th><th scope="col">Environment</th><th scope="col">Severity</th><th scope="col">Detected</th><th scope="col">Status</th></tr></thead>
    <tbody role="rowgroup">{incidents.map((incident) => <tr key={incident.id} role="row"><td role="cell"><Link className="table-link" to={`/investigations?incident=${incident.id}`}>{label(incident.step)}</Link>
      <span className="table-secondary mono">{references[incident.workflow_id] || shortId(incident.id)}</span></td>
      <td role="cell" data-label="Environment">{names[incident.environment] || label(incident.environment)}</td>
      <td role="cell" data-label="Severity"><Badge tone={incident.severity === "high" ? "red" : incident.severity === "medium" ? "amber" : "muted"}>{label(incident.severity)}</Badge></td>
      <td role="cell" data-label="Detected">{timestamp(incident.created_at)}</td><td role="cell" data-label="Status"><Badge tone={incident.status === "open" ? "red" : "muted"}>{label(incident.status)}</Badge></td></tr>)}</tbody>
  </table></div>;
}

export const faultOptions = [
  ["dropped_webhook", "Dropped webhook", "A system never receives the message it needs to start the next step."],
  ["stale_state", "Stale database state", "The system accepts a message but leaves its record marked as pending."],
  ["missing_record", "Missing downstream record", "A system accepts a message but never saves the expected record."],
  ["duplicate_event", "Duplicate event", "The service ignores a second copy of the same message. The agent flags the duplicate for review instead of replaying it."],
  ["service_outage", "Temporary service outage", "The target service becomes unavailable for a limited time."],
  ["failed_notification", "Failed notification", "The system fails to send the final notification."],
  ["out_of_order", "Out-of-order event", "A message arrives before the previous step finishes."],
  ["malformed_payload", "Malformed payload", "A system rejects the message because its reference number is missing."],
] as const;

export function WorkflowMap({ group, workflow, target }: {
  group: EnvironmentData; workflow: Workflow; target?: string;
}) {
  const icons = group.environment.id === "recruitment" ? [FileText, ClipboardList, ClipboardCheck, Database, Mail]
    : group.environment.id === "e-commerce" ? [ShoppingBag, CircleX, Undo2, CreditCard, Mail]
    : [Send, CreditCard, Database, FileText, Mail];
  const steps = group.environment.steps.map(step => {
    const record = workflow.records.find((item) => item.step === step.id);
    const unavailable = group.services.some((item) => item.service === step.service && item.status === "unavailable");
    const problem = group.incidents.some((item) => item.workflow_id === workflow.id && item.status === "open" && item.step === step.id);
    return { step, record, unavailable, problem, alert: problem || unavailable || record?.status === "failed" };
  });
  const kind = workflowModels(group.environment.id, steps.map(item => item.alert));
  return <div className="model-map">
    <ModelStage key={kind} kind={kind} />
    <ol className="workflow-map" aria-label="Workflow steps">
    {steps.map(({step, record, unavailable, problem, alert}, index) => {
      const selected = step.id === target;
      const Icon = alert ? TriangleAlert : selected ? Crosshair : icons[index] ?? Database;
      const complete = record?.status === "complete";
      const status = unavailable ? "Unavailable" : problem ? "Incident" : alert ? "Failed" : selected ? "Target" : record ? label(record.status) : "No record";
      const Marker = alert ? AlertCircle : selected ? Crosshair : complete ? CircleCheck : null;
      return <li key={step.id} className={alert ? "issue" : selected ? "target" : complete ? "done" : ""}>
        <span><Icon size={21} aria-hidden="true" /></span><strong>{label(step.id)}</strong>
        <small>{Marker && <Marker size={14} aria-hidden="true" />}{status}</small>
      </li>;
    })}
  </ol></div>;
}
