import { useEffect, useRef } from "react";
import { ArrowRight, CheckCircle2, CreditCard, Database } from "lucide-react";

export function ModelStage({ kind }: { kind: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    let active = true;
    let dispose: (() => void) | undefined;
    // Defer Three.js until a scene approaches the viewport. The HTML stays usable on its own.
    const observer = new IntersectionObserver(entries => {
      if (!entries.at(-1)?.isIntersecting) return;
      observer.disconnect();
      void import("./scene").then(({ mountScene }) => {
        if (!active) return;
        dispose = mountScene(canvas, kind);
        if (!dispose) canvas.dataset.unavailable = "true";
      }).catch(error => {
        if (!active) return;
        console.warn("3D scene could not load. Keeping the static illustration.", error);
        canvas.hidden = true;
      });
    }, { rootMargin: "240px" });
    observer.observe(canvas);
    return () => {
      active = false;
      observer.disconnect();
      dispose?.();
    };
  }, [kind]);
  return <canvas aria-hidden="true" ref={ref} key={kind} className="model-stage" />;
}

const chapters = [
  {
    title: "Payment received.", accent: "Record missing.",
    text: "A student pays their fees. The payment succeeds, but the campus system has no student record. GhostProcess flags the gap.",
  },
  {
    title: "Trace the", accent: "missing step.",
    text: "The agent compares the payment event with the campus records. It shows you what would change and asks for approval before it restores the record.",
  },
  {
    title: "Check the", accent: "result.",
    text: "After approval, the agent restores the record. Independent checks confirm that the system generated a receipt and sent a confirmation before the recovery is marked verified.",
  },
];

export function RecoveryStory({ start }: { start: () => void }) {
  return <section className="walkthrough" aria-label="Example recovery" id="walkthrough" tabIndex={-1}>
    <div className="story-stage" aria-hidden="true">
      <div className="story-orbit" />
      <div className="story-fallback"><CreditCard /><Database /><CheckCircle2 /></div>
      <ModelStage kind="story" />
    </div>
    <div className="story-chapters">
      {chapters.map(({title,accent,text},i) => <article key={title}>
        <div>
          <span className="eyebrow">Education example · 0{i+1} / 03</span>
          <h2>{title}<br/><em>{accent}</em></h2>
          <p>{text}</p>
          {i === 2 && <button className="btn primary" onClick={start}>Try this simulation <ArrowRight size={17} /></button>}
        </div>
      </article>)}
    </div>
  </section>;
}

export function workflowModels(environment: string, issues: boolean[]) {
  const sequence = environment === "e-commerce" ? ["bag","receipt","refund","payment","mail"]
    : environment === "recruitment" ? ["record","receipt","seal","database","mail"]
    : ["record","payment","database","receipt","mail"];
  return issues.map((issue, i) => issue ? "issue" : sequence[i] ?? "record").join(",");
}
