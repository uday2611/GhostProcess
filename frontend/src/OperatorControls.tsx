import { Archive, RotateCcw } from "lucide-react";
import { type FormEvent, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useNavigate } from "react-router-dom";
import { environmentPath, type Incident, label, request, shortId, type Workflow } from "./api";
import { useConsole } from "./console";
import { Notice } from "./ui";

type Props = {
  workflow: Workflow;
  incident?: Incident;
  disabled?: boolean;
  onReset?: () => void;
};

export function OperatorControls({ workflow, incident, disabled, onReset }: Props) {
  const { token, connect, refresh, secured, publicData } = useConsole();
  const navigate = useNavigate();
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const [mode, setMode] = useState<"close" | "reset">("reset");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState("");
  const closing = mode === "close";
  const group = publicData.data?.find((item) => item.environment.id === workflow.environment);
  const issues = group?.incidents.filter((item) => item.workflow_id === workflow.id && item.status === "open") ?? [];
  const active = secured.data?.runs.some((run) => run.workflow_id === workflow.id &&
    ["queued", "running", "awaiting_approval"].includes(run.status));
  const closed = incident?.status === "closed";
  const reference = String(workflow.subject.reference);
  function open(action: "close" | "reset") {
    if (!token) { connect(); return; }
    setReason("");
    setError("");
    setSuccess("");
    setMode(action);
    dialog.current?.showModal();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    event.stopPropagation();
    if (!token || busy || active || (closing && (!reason.trim() || incident?.status !== "open"))) return;
    setBusy(true);
    setError("");
    try {
      const path = environmentPath(workflow.environment);
      if (closing && incident) {
        await request(path + "/incidents/" + incident.id + "/close", { token, body: { reason: reason.trim() } });
        setSuccess("Incident closed without resolution.");
      } else {
        await request(path + "/workflows/" + workflow.id + "/reset", { token, body: { incident_id: incident?.id } });
        if (onReset) {
          onReset();
        } else {
          navigate("/chaos-lab?environment=" + workflow.environment + "&workflow=" + workflow.id, {
            state: { resetWorkflow: workflow.id },
          });
        }
      }
      dialog.current?.close();
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save the change.");
    } finally { setBusy(false); }
  }

  return <div className="operator-controls">
    {active ? <span className="small-text muted">Finish or cancel the investigation before changing this workflow.</span> :
      <div className="button-row">
        {incident?.status === "open" && !success && <button className="btn small" type="button" disabled={busy || disabled} onClick={() => open("close")}>
          <Archive size={15} />Close incident</button>}
        <button type="button" className="btn small" disabled={busy || disabled} onClick={() => open("reset")}>
          <RotateCcw size={15} />Reset workflow</button>
      </div>}
    {(closed || success) && <div role="status" className="operator-result">
      {success || "Incident closed without resolution."} <Link className="text-link" to="/audit?tab=operator">View operator history</Link>
    </div>}
    {createPortal(<dialog ref={dialog} aria-labelledby={title} onCancel={(event) => { if (busy) event.preventDefault(); }}>
      <form className="dialog-content" onSubmit={submit}>
        <span className="eyebrow">{label(workflow.environment)} · {reference}</span>
        <h2 id={title}>{closing ? "Close without resolution?" : "Reset this workflow?"}</h2>
        {closing && incident ? <>
          <p>Close incident {shortId(incident.id)} at {label(incident.step)}. This removes it from the open queue without repairing the workflow. Other incidents stay unchanged.</p>
          <label className="field">Reason for closing
            <textarea required maxLength={500} rows={3} value={reason} onChange={(event) => setReason(event.target.value)}
              placeholder="Explain why this issue can be closed" />
          </label>
          <p>Saved in operator history and case reports. Leave out secrets and personal data.</p>
        </> : <>
          <p>Restore the sample records for {reference} and clear its events, incidents and injected failures. This removes it from any current challenge.</p>
          <p>Other workflows, investigation reports and operator history are retained. This cannot be undone.</p>
        </>}
        {issues.length > 1 && <p>This workflow currently has {issues.length} open incidents.</p>}
        {error && <Notice>{error}</Notice>}
        <div className="dialog-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit" className="btn danger" disabled={busy || active || (closing && (!reason.trim() || closed))}>
            {busy ? "Saving…" : closing ? "Confirm closure" : "Confirm reset"}</button>
        </div>
      </form>
    </dialog>, document.body)}
  </div>;
}
