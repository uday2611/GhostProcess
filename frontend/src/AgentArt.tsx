import { Check, FileText } from "lucide-react";
import { ModelStage } from "./ModelStage";
import agent from "./agent.png";

export function AgentArt() {
  return <div className="agent-art" aria-hidden="true">
    <svg viewBox="0 0 460 160" fill="none">
      <path d="M64 88 Q116 10 222 82 T396 68" stroke="#b5a590" strokeWidth="1.5" strokeDasharray="3 5" />
      <g fill="#2446c7">
        <path d="M132 104q0 11 10 11-10 0-10 11 0-11-10-11 10 0 10-11M315 23q0 9 8 9-8 0-8 9 0-9-8-9 8 0 8-9" />
        <circle cx="334" cy="48" r="2.4"/><circle cx="112" cy="100" r="2"/>
      </g>
    </svg>
    <span className="paper-node"><FileText /></span>
    <img src={agent} alt="" width="160" height="160" />
    <span className="check-node"><Check strokeWidth={3} /></span>
    <ModelStage kind="intro" />
  </div>;
}
