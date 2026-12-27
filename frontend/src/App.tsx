import {
  ArrowDown, ArrowRight, History, BookOpen, ArrowUpRight, FlaskConical, GitBranch, ShieldCheck, GraduationCap, ShoppingBag, Users,
  KeyRound, LayoutDashboard, ListChecks, Menu, ScanSearch, X,
} from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { RecoveryStory } from "./ModelStage";
import { AgentArt } from "./AgentArt";
import { recovery, request, timestamp } from "./api";
import { ConsoleProvider, useConsole } from "./console";
import { CommandCenter, WorkflowExplorer } from "./overview";
import { ApprovalCenter, AuditHistory, ChaosLab, RecoveryMemory } from "./operations";
import { InvestigationStudio } from "./studio";
import { CaseReplay } from "./replay";
import { Empty, Loading, Notice, Panel } from "./ui";

const navigation = [
  { path: "/", name: "Command Center", icon: LayoutDashboard },
  { path: "/chaos-lab", name: "Chaos Lab", icon: FlaskConical },
  { path: "/workflows", name: "Workflows", icon: GitBranch },
  { path: "/investigations", name: "Investigations", icon: ScanSearch },
  { path: "/approvals", name: "Approvals", icon: ListChecks },
  { path: "/audit", name: "History", icon: History },
  { path: "/recovery-memory", name: "Recovery insights", icon: BookOpen },
];

function Brand() {
  return <span className="brand">
    <img className="brand-mark" src={new URL("./ghostprocess.svg", import.meta.url).href} alt="" width="34" height="34" />
    <strong>GhostProcess<span className="brand-ai"> AI</span></strong>
  </span>;
}

function Connection() {
  const { online } = useConsole();
  return <span className="connection" role="status"><span className={`status-dot ${online ? "healthy-dot" : "tone-red"}`} />
    {online ? "Backend connected" : "Backend not connected"}</span>;
}

const examples = [
  { id: "education", name: "Education", example: "Missing student record", icon: GraduationCap },
  { id: "e-commerce", name: "E-commerce", example: "Missing refund request", icon: ShoppingBag },
  { id: "recruitment", name: "Recruitment", example: "Missing assessment result", icon: Users },
];

const guide = [
  ["Create a failure", "Choose a sample, then select Inject failure in Chaos Lab."],
  ["Investigate", "Select Investigate and Recover to trace the missing step."],
  ["Check the result", "Review any requested approval, then inspect the verification result."],
];

function Welcome({ openOperator }: { openOperator: () => void }) {
  const { demoExpired, token } = useConsole();
  const navigate = useNavigate();
  const [showGuide, setShowGuide] = useState(false);
  const chooser = useRef<HTMLDivElement>(null);
  function chooseExample(id: string) {
    navigate("/chaos-lab?environment=" + id);
    if (!token) openOperator();
  }
  return <div className="welcome">
    <header className="mast"><div className="shell"><Brand />
      <div className="welcome-tools">
        <button onClick={() => {
          setShowGuide(!showGuide);
          chooser.current?.focus({ preventScroll: true });
          chooser.current?.scrollIntoView({ block: "nearest" });
        }}>{showGuide ? "Show workflows" : "Show guide"}</button>
        <Connection />
      </div>
    </div></header>
    <main>
      <div className="shell hero">
      <section className="pitch">
        <h1 className="eyebrow">GhostProcess AI demo</h1>
        <h2>Find the fault.<br /><em>Restore</em> the flow.</h2>
        <p>See how an AI agent traces a stalled workflow across systems. Review the proposed repair and check whether it worked.</p>
        <div className="example-key">
          <h3 className="eyebrow">An example from education</h3>
          <div><span>Payment</span><b className="tone-green">Complete</b><small className="example-detail">Payment goes through.</small></div>
          <div><span>Record</span><b className="tone-red">Missing</b><small className="example-detail">No student record appears.</small></div>
          <div><span>Repair</span><b className="tone-amber">Review</b><small className="example-detail">You decide whether to proceed.</small></div>
        </div>
        <button className="tour-jump" onClick={() => {
          const tour = document.getElementById("walkthrough");
          tour?.focus({ preventScroll: true });
          tour?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
        }}><ArrowDown size={28} />Explore the recovery in 3D</button>
      </section>
      <div className="chooser" ref={chooser} tabIndex={-1}>
        <div className="segmented" role="group" aria-label="Demo options">
          <button aria-pressed={!showGuide} onClick={() => setShowGuide(false)}>Try a workflow<small>Choose a sample failure</small></button>
          <button aria-pressed={showGuide} onClick={() => setShowGuide(true)}>How it works<small>Follow the recovery steps</small></button>
        </div>
        <section className="examples panel">
          <AgentArt />
          {showGuide ? <ol className="quick-guide">{guide.map(([title, body], i) =>
            <li key={title}><span className="mono">0{i + 1}</span><div><strong>{title}</strong><small>{body}</small></div></li>
          )}</ol> : <div className="samples">{examples.map(({ id, icon: Icon, name, example }) =>
            <button key={id} onClick={() => chooseExample(id)}>
              <Icon size={22} strokeWidth={1.6} /><span><strong>{name}</strong><small>{example}</small></span>
              <ArrowUpRight size={17} />
            </button>)}</div>}
          {demoExpired && <Notice>Your session ended. Start a new demo to try again.</Notice>}
          <div className="entry-actions">
            <span><ShieldCheck size={16} />Simulation only</span>
            {token ? <Link className="btn primary" to="/">Open Command Center <ArrowRight size={17} /></Link>
              : <button className="btn primary" onClick={openOperator}>Open demo access <ArrowRight size={17} /></button>}
          </div>
        </section>
        <p className="simulation-note">All records are fictional. No real systems are changed.</p>
      </div>
      </div>
      <RecoveryStory start={() => chooseExample("education")} />
    </main>
  </div>;
}

function OperatorDialog({ open, close }: { open: boolean; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { token, setToken, demoInfo, demoStatus, startDemo } = useConsole();
  const publicDemo = demoInfo.data?.public_demo;
  const [candidate, setCandidate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const element = dialog.current;
    if (open && element && !element.open) {
      setCandidate("");
      setError("");
      element.showModal();
    } else if (!open && element?.open) element.close();
  }, [open]);
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (publicDemo) await startDemo(candidate);
      else {
        const candidateToken = candidate.trim();
        await request(recovery + "/provider", { token: candidateToken });
        setToken(candidateToken);
      }
      close();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not connect.");
    } finally {
      setBusy(false);
    }
  }
  return <dialog ref={dialog} aria-labelledby="operator-dialog-title" onClose={close}
    onCancel={(event) => { if (busy) event.preventDefault(); }}>
    <form onSubmit={save} className="dialog-content">
      <div className="dialog-header"><span className="icon-box tone-cyan"><KeyRound size={18} /></span>
        <button type="button" className="icon-button" onClick={close} aria-label="Close operator access" disabled={busy}><X size={19} /></button></div>
      <h2 id="operator-dialog-title">{publicDemo ? (token ? "Your demo session" : "Start your demo") : "Operator access"}</h2>
      {publicDemo ? <p>You’ll get a private set of sample workflows. Your changes and history disappear when the session expires or the server restarts.</p> :
        <p>Enter the simulation operator token configured in the backend. It is kept in this browser tab.</p>}
      {publicDemo && demoStatus && <div className="muted small-text">
        <p>Expires {timestamp(demoStatus.expires_at)}</p>
        <p>{demoStatus.runs_remaining} recovery starts and {demoStatus.mutations_remaining} simulation changes remaining</p>
      </div>}
      {(!publicDemo || (!token && demoInfo.data?.access_code_required)) && <label className="field">
        {publicDemo ? "Demo access code" : "Operator token"}
        <input type="password" autoComplete="off" maxLength={256} value={candidate} onChange={(event) => setCandidate(event.target.value)} required />
      </label>}
      {error && <Notice>{error}</Notice>}
      <div className="dialog-actions">
        {token && !publicDemo && <button type="button" className="btn" disabled={busy} onClick={() => { setToken(""); close(); }}>Disconnect</button>}
        {publicDemo && token ? <button type="button" className="btn primary" onClick={close}>Done</button> :
          <button type="submit" className="btn primary" disabled={busy || ((!publicDemo || demoInfo.data?.access_code_required) && !candidate.trim())}>
            {busy ? "Connecting…" : publicDemo ? "Start demo" : "Connect"}<ArrowRight size={15} />
          </button>}
      </div>
    </form>
  </dialog>;
}

function OpenApprovals({ openOperator }: { openOperator: () => void }) {
  const { startDemo, demoInfo, demoExpired } = useConsole();
  const [error, setError] = useState("");
  const started = useRef(false);
  const needsAccess = demoExpired || demoInfo.data?.access_code_required;
  useEffect(() => {
    if (needsAccess || started.current) return;
    started.current = true;
    void startDemo("").catch((cause) => {
      setError(cause instanceof Error ? cause.message : "Could not open the demo.");
    });
  }, [needsAccess, startDemo]);
  return <div className="shell">
    <header className="mast"><div className="shell"><Link to="/"><Brand /></Link><Connection /></div></header>
    <main className="main-content">
      <Panel title="Approvals" description="This page uses a private simulation session.">
        {error && <Notice>{error}</Notice>}
        {needsAccess || error ? <div className="content-stack"><div className="button-row">
          <button className="btn primary" onClick={openOperator}>Open demo access <ArrowRight size={16} /></button>
          <Link className="btn" to="/">Home</Link>
        </div></div> : <Loading>Opening approvals…</Loading>}
      </Panel>
    </main>
  </div>;
}

function Layout({ openOperator }: { openOperator: () => void }) {
  const { token, demoInfo, secured } = useConsole();
  const publicDemo = demoInfo.data?.public_demo;
  const operatorLabel = publicDemo ? (token ? "Demo session" : "Start demo") : (token ? "Operator connected" : "Operator access");
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  const pending = secured.data?.analytics.awaiting_approval;
  useEffect(() => {
    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setMenuOpen(false);
    }
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, []);
  useEffect(() => {
    window.scrollTo(0, 0);
    setMenuOpen(false);
  }, [location.pathname, token]);
  if (!demoInfo.data) return <main className="main-content">
    {demoInfo.error ? <Panel title="Could not connect"><Notice retry={demoInfo.refresh}>{demoInfo.error}</Notice></Panel>
      : <Loading>Opening GhostProcess AI…</Loading>}
  </main>;
  if (publicDemo && !token && /^\/approvals\/?$/.test(location.pathname)) return <OpenApprovals openOperator={openOperator} />;
  if (publicDemo && (!token || location.pathname === "/welcome")) return <Welcome openOperator={openOperator} />;
  return <div className="layout">
    <a className="skip-link" href="#main-content">Skip to content</a>
    {menuOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}
    <header className="mast workspace-bar">
      <div className="shell">
        <button type="button" className="icon-button menu-trigger" aria-label={menuOpen ? "Close menu" : "Open navigation"} aria-expanded={menuOpen} aria-controls="workspace-navigation" onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? <X size={19} /> : <Menu size={19} />}</button>
        <Link to={publicDemo ? "/welcome" : "/"} onClick={() => setMenuOpen(false)}><Brand /></Link>
        <nav id="workspace-navigation" className={menuOpen ? "open" : ""} aria-label="Main navigation">
          {navigation.map(({ path, name, icon: Icon }) =>
            <NavLink key={path} end={path === "/"} to={path} onClick={() => setMenuOpen(false)}>
              <Icon size={16} aria-hidden="true" /><span>{name}</span>
              {path === "/approvals" && !!pending && <b className="nav-count">{pending}</b>}
            </NavLink>)}
        </nav>
        <button className="btn small operator-button" onClick={openOperator} aria-label={operatorLabel}><KeyRound size={15} aria-hidden="true" /><span>{operatorLabel}</span></button>
      </div>
    </header>
    <div className="shell">
      <main id="main-content" className="main-content">
        <Routes>
          <Route path="/" element={<CommandCenter />} />
          <Route path="/workflows" element={<WorkflowExplorer />} />
          <Route path="/investigations/:runId?" element={<InvestigationStudio />} />
          <Route path="/investigations/:runId/replay" element={<CaseReplay />} />
          <Route path="/chaos-lab" element={<ChaosLab />} />
          <Route path="/approvals" element={<ApprovalCenter />} />
          <Route path="/audit" element={<AuditHistory />} />
          <Route path="/recovery-memory" element={<RecoveryMemory />} />
          <Route path="*" element={<Empty title="Page not found" description="Choose a destination from the workspace navigation." action={<Link className="btn" to="/">Command Center</Link>} />} />
        </Routes>
      </main>
      <footer className="console-footer"><span><FlaskConical size={14} /> Simulation only</span><Connection /></footer>
    </div>
  </div>;
}

export default function App() {
  const [operatorOpen, setOperatorOpen] = useState(false);
  const openOperator = () => setOperatorOpen(true);
  return <BrowserRouter><ConsoleProvider onConnect={openOperator}>
    <Layout openOperator={openOperator} />
    <OperatorDialog open={operatorOpen} close={() => setOperatorOpen(false)} />
  </ConsoleProvider></BrowserRouter>;
}
