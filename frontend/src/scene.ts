import {
  AmbientLight, DirectionalLight, Group, HemisphereLight, Mesh,
  OrthographicCamera, Scene, WebGLRenderer, MathUtils,
} from "three";
import { chapterProgress } from "./tour";
import { database, ghost, payment, record, seal, stepModel } from "./models";

const { clamp, smoothstep, lerp } = MathUtils;

function makeObjects(kind: string) {
  if (kind === "intro") return [ghost(),record(),seal()];
  if (kind === "story") return [payment(),database(),record(),seal(),ghost()];
  return kind.split(",").map(stepModel);
}

// Orthographic units keep the models aligned with the HTML captions at every width.
export function mountScene(canvas: HTMLCanvasElement, kind: string) {
  const host=canvas.parentElement!;
  const intro=kind==="intro", story=kind==="story";
  const map=!intro && !story;
  const nodes=map ? Array.from(host.querySelectorAll<HTMLElement>("li > span:first-child")) : [];
  const chapters=story ? Array.from(host.closest(".walkthrough")!.querySelectorAll("article")) : [];
  const context=canvas.getContext("webgl2",{alpha:true,antialias:true});
  if (!context) return;
  const renderer=new WebGLRenderer({canvas,context,alpha:true,antialias:true});
  renderer.setPixelRatio(clamp(window.devicePixelRatio, map || intro ? 1.5 : 1, 2));
  const scene=new Scene();
  const camera=new OrthographicCamera(-1,1,1,-1,.01,3000);
  camera.position.z=1000;
  const sun=new DirectionalLight(0xfff7e9,2.05);
  sun.position.set(-3,5,4);
  const rim=new DirectionalLight(0xbad7ff,2.8);
  rim.position.set(3,3,-3);
  const fill = new DirectionalLight(0xe7efff, .86);
  fill.position.set(4, 1, 4);
  scene.add(sun, rim, fill, new HemisphereLight(0xfffbef, 0xa7b2ea, 1.28), new AmbientLight(0xffffff, .25));
  const models=makeObjects(kind);
  const wave=models[0]?.getObjectByName("wave");
  scene.add(...models);

  const motion=matchMedia("(prefers-reduced-motion: reduce)");
  let visible=false, frame=0, width=0, height=0;
  let cursorX=0, cursorY=0, x=0, y=0, hover=-1;
  let started=0, lastTime=0;
  let anchors: {x:number;y:number;size:number}[]=[];
  function size() {
    const rect=canvas.getBoundingClientRect();
    width=rect.width; height=rect.height;
    if (!width || !height) return;
    renderer.setSize(width,height,false);
    Object.assign(camera,{left:-width/2,right:width/2,top:height/2,bottom:-height/2});
    camera.updateProjectionMatrix();
    anchors=nodes.map(node=>{
      const box=node.getBoundingClientRect();
      return {x:box.left+box.width/2-rect.left-width/2,y:height/2-(box.top+box.height/2-rect.top),size:box.width};
    });
    request();
  }

  function drawStory(progress: number) {
    const [card,stack,id,check,agent]=models;
    const inspect=smoothstep(progress,.08,.96);
    const repair=smoothstep(progress,1.04,1.96);
    const spread=Math.sin(inspect*Math.PI/2)*Math.cos(repair*Math.PI/2);
    const unit=Math.min(width,height)/4.65;
    function pose(model: Group, left: number, up: number, scale: number, depth: number) {
      model.position.set(left*unit,up*unit,depth*unit);
      model.scale.setScalar(scale*unit);
    }
    pose(card,lerp(-.25,-1.34,inspect),lerp(.54,.98,inspect)+repair*.38,lerp(1.25,.46,inspect)-.11*repair,-.60);
    card.rotation.set(-.17+y*.18,-.38+inspect*.85+x*.22,.20+.15*inspect);
    pose(stack,.1,-1.02+.53*inspect,.82+.39*inspect,0);
    stack.rotation.set(.3+y*.11,progress*.44+x*.30,0);
    stack.children.forEach((tier,i)=>{tier.position.y=(i-1)*(.45+.22*spread);});
    pose(id,1.40-.94*repair,-.74+1.63*inspect-1.14*repair,.52+.27*spread-.32*repair,.85);
    id.rotation.set(.12,-.48+inspect*.92+x*.18,-.22+.26*repair);
    pose(check,1.14-.42*repair,-.48+.89*repair,.001+repair*1.32,1.45);
    check.rotation.set(-.14,-.36+(1-repair)*1.32+x*.22,.09);
    pose(agent,-1.38+.18*inspect,-.8+.29*inspect+.58*repair,.61+.13*repair,1.36);
    agent.rotation.set(.06+y*.2,.5+x*.3,-.19+.26*inspect);
  }

  function draw(time: number) {
    frame=0;
    if (!visible || !width || !height) return;
    if (!started) started=time;
    const elapsed=motion.matches?5:(time-started)/1000;
    const amount=1-Math.exp(-Math.min(64,time-lastTime)*.012);
    lastTime=time;
    x=motion.matches?0:lerp(x,cursorX,amount);
    y=motion.matches?0:lerp(y,cursorY,amount);
    if (intro) {
      const [agent,sheet,check]=models;
      const s=height*.425;
      const t=motion.matches?0:clamp(-host.getBoundingClientRect().top/height+.85,0,1);
      const float=Math.sin(elapsed*4.2)*Math.max(0,1-elapsed/4);
      agent.scale.setScalar(s);
      agent.position.set(x*s*.10,s*(.08+float*.08+t*.05),0);
      agent.rotation.set(.04+y*.27,-.17+x*.41+t*.55,.12-float*.05);
      if (wave) wave.rotation.z=-.75+float*.31;
      [sheet,check].forEach((object,i)=>{
        const sign=i*2-1;
        object.scale.setScalar(s*.49);
        object.position.set(sign*width*(.338-.056*t),sign*s*(.13+.26*t+float*.12),0);
        object.rotation.set(.17+y*.2,-sign*.4+x*.35+sign*t*1.4,-sign*.2);
      });
    } else if(story) {
      const p = chapterProgress(chapters);
      drawStory(motion.matches ? Math.round(p) : p);
    } else {
      models.forEach((object,i)=>{
        const anchor=anchors[i];
        const enter=smoothstep(elapsed,.07*i,.07*i+.56);
        const lift=!motion.matches && hover===i;
        object.position.set(anchor.x,anchor.y+(lift?3:0),0);
        object.scale.setScalar(anchor.size*(.375+.042*enter));
        object.rotation.set(.24+y*.13,-.34+x*.18+(1-enter)*.56+(lift ? .32 : 0),.045);
      });
    }
    renderer.render(scene,camera);
    if (!host.dataset.rendered) host.dataset.rendered="true";
    if (elapsed<(intro ? 4 : map ? .9 : 0) || Math.abs(x-cursorX)+Math.abs(y-cursorY)>.003) request();
  }
  function request() {
    if (visible && !frame) frame=requestAnimationFrame(draw);
  }
  function pointer(e: PointerEvent) {
    if (motion.matches || e.pointerType==="touch") return;
    const r=host.getBoundingClientRect();
    cursorX=clamp((e.clientX-r.left)/r.width*2-1,-1,1);
    cursorY=clamp((e.clientY-r.top)/r.height*2-1,-1,1);
    hover=nodes.findIndex(node=>node.parentElement?.contains(e.target as Node));
    request();
  }
  function reset() {cursorX=cursorY=0;hover=-1;request();}
  function lost() {observer.disconnect(); visible=false; delete host.dataset.rendered; canvas.dataset.unavailable='true';}
  const observer=new IntersectionObserver(entries=>{
    visible=entries.at(-1)?.isIntersecting ?? false;
    if(visible) size();
  });
  const resize=new ResizeObserver(size);
  resize.observe(canvas);
  observer.observe(canvas);
  if (!map) window.addEventListener("scroll",request,{passive:true});
  window.addEventListener("resize",size);
  host.addEventListener("pointermove",pointer);
  host.addEventListener("pointerleave",reset);
  motion.addEventListener("change",reset);
  canvas.addEventListener("webglcontextlost",lost);
  return ()=>{
    observer.disconnect(); resize.disconnect();
    window.removeEventListener("scroll",request);
    window.removeEventListener("resize",size);
    host.removeEventListener("pointermove",pointer);
    host.removeEventListener("pointerleave",reset);
    canvas.removeEventListener("webglcontextlost",lost);
    motion.removeEventListener("change",reset);
    cancelAnimationFrame(frame);
    delete host.dataset.rendered;
    scene.traverse(child=>{
      if (child instanceof Mesh) {
        child.geometry.dispose();
        child.material.dispose();
      }
    });
    renderer.dispose();
    renderer.forceContextLoss();
  };
}
