import { ArrowLeft, Download, History, Pause, Play, RotateCcw, StepForward } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { downloadReport, label, loadTimeline, shortId, timestamp } from "./api";
import { useConsole, useResource } from "./console";
import { Badge, Empty, Loading, Notice, OperatorGate, PageHeading, Panel } from "./ui";

export function ReportDownload({ runId }: { runId: string }) {
  const { token } = useConsole();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setBusy(true);
    setError("");
    try {
      await downloadReport(runId, token);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not download the report.");
    } finally { setBusy(false); }
  }
  return <div className="report-download">
    <button type="button" className="btn small" disabled={busy} onClick={() => void save()}>
      <Download size={15} />{busy ? "Downloading…" : "Download report"}
    </button>
    {error && <Notice retry={() => void save()}>{error}</Notice>}
  </div>;
}

function Playback({ runId }: { runId: string }) {
  const { token } = useConsole();
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const load = useCallback((signal: AbortSignal) => loadTimeline(runId, token, signal), [runId, token]);
  const timeline = useResource(load);
  const events = timeline.data ?? [];
  const last = events.length - 1;
  const selected = events[position];
  useEffect(() => {
    if (!playing || position >= last) return;
    const timer = window.setTimeout(() => {
      setPosition(position + 1);
      if (position + 1 === last) setPlaying(false);
    }, 650);
    return () => window.clearTimeout(timer);
  }, [playing, position, last]);

  return <Panel title="Recorded timeline" description={`Run ${shortId(runId)} · Chronological event playback`}
    action={<Badge tone="amber" dot={false}><History size={14} />Replay mode</Badge>}>
    {timeline.error && <Notice retry={timeline.refresh}>{timeline.error}</Notice>}
    {!timeline.data ? !timeline.error && <Loading>Loading stored activity…</Loading> :
      !events.length ? <Empty icon={History} title="No recorded events" description="Playback becomes available once this run records activity." /> :
        <div className="content-stack">
          <div className="button-row playback-controls">
            <button type="button" className="btn primary" disabled={last < 1} onClick={() => {
              if (playing) setPlaying(false);
              else { if (position >= last) setPosition(0); setPlaying(true); }
            }}>{playing ? <Pause size={16} /> : <Play size={16} />}{playing ? "Pause" : "Play"}</button>
            <button type="button" className="btn" disabled={position >= last} onClick={() => { setPlaying(false); setPosition(position + 1); }}><StepForward size={16} />Next event</button>
            <button type="button" className="btn" onClick={() => { setPlaying(false); setPosition(0); }}><RotateCcw size={16} />Restart replay</button>
            <span className="mono muted">{position + 1} / {events.length}</span>
          </div>
          <label className="field replay-seek">Seek to event<input type="range" min={0} max={last} value={position}
            onChange={(event) => { setPlaying(false); setPosition(Number(event.target.value)); }} /></label>
          {selected && <div className="finding" aria-live={playing ? "off" : "polite"}><History size={17} /><div>
            <strong>{label(selected.phase || selected.tool || selected.kind)}</strong>
            <p>{selected.summary}</p><time dateTime={selected.created_at} className="mono">{timestamp(selected.created_at)}</time>
          </div></div>}
          <ol className="activity-list replay-list" aria-label="Stored activity in chronological order">
            {events.slice(0, position + 1).map((event) => <li key={event.id}><span className={event.id === selected?.id ? "timeline-dot active" : "timeline-dot"} />
              <div><strong>{label(event.phase || event.tool || event.kind)}</strong><p>{event.summary}</p><time dateTime={event.created_at}>{timestamp(event.created_at)}</time></div>
            </li>)}
          </ol>
        </div>}
  </Panel>;
}

export function CaseReplay() {
  const { runId } = useParams();
  const { token } = useConsole();
  if (!runId) return null;
  return <>
    <PageHeading title="Case Replay" description="Step through the agent’s decisions without running the repair again."
      actions={<><Link to={`/investigations/${runId}`} className="btn small"><ArrowLeft size={15} />Investigation</Link>
        {token && <ReportDownload runId={runId} />}</>} />
    <Notice>Replay mode. Playback uses stored events from this case.</Notice>
    {token ? <Playback key={runId} runId={runId} /> : <Panel title="Recorded timeline"><OperatorGate /></Panel>}
  </>;
}
