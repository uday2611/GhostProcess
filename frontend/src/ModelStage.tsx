import { useEffect, useRef, useState } from "react";
import { chapterProgress, readingLine } from "./tour";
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
    step: "Detect", title: "Payment received.", accent: "Record missing.",
    text: "The payment went through, but the campus system has no student record. GhostProcess flags the missing record.",
  },
  {
    step: "Review", title: "Trace the", accent: "missing step.",
    text: "The agent compares the payment with campus records. You can review the proposed changes and approve or reject the repair.",
  },
  {
    step: "Verify", title: "Check the", accent: "result.",
    text: "After approval, the agent restores the record. Independent checks verify the record, receipt and confirmation before the case is marked recovered.",
  },
];

export function RecoveryStory({ start }: { start: () => void }) {
  const [current, setCurrent] = useState(0);
  const text = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const articles = Array.from(text.current!.querySelectorAll("article"));
    let frame = 0;
    function update() {
      frame = 0;
      setCurrent(Math.round(chapterProgress(articles)));
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(update);
    }
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      cancelAnimationFrame(frame);
    };
  }, []);

  function jump(index: number) {
    const rect = text.current!.children[index].getBoundingClientRect();
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollBy({
      top: rect.top + rect.height / 2 - readingLine(),
      behavior: reduced ? "instant" : "smooth",
    });
  }

  return <section className="walkthrough" aria-label="Example recovery" id="walkthrough" tabIndex={-1}>
    <div className="story-figure">
      <div className="story-stage" aria-hidden="true">
        <div className="story-orbit" />
        <div className="story-fallback"><CreditCard /><Database /><CheckCircle2 /></div>
        <ModelStage kind="story" />
      </div>
      <div className="chapter-links" role="group" aria-label="Recovery walkthrough">
        {chapters.map(({ step }, i) => <button key={step} aria-current={i === current ? "step" : undefined}
          aria-controls={"chapter-" + i} onClick={() => jump(i)}>
          <span aria-hidden="true">{i + 1}</span>{step}
        </button>)}
      </div>
    </div>
    <div className="story-chapters" ref={text}>
      {chapters.map(({title,accent,text},i) => <article key={title} id={"chapter-" + i}>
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
