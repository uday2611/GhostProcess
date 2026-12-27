import {
  CatmullRomCurve3, CylinderGeometry, Group, LatheGeometry, Mesh, MeshStandardMaterial,
  Object3D, SphereGeometry, TubeGeometry, Vector2, Vector3,
} from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

const blue = 0x2848d7, deep = 0x15268b, paper = 0xfffbf3, mint = 0x22ab80, gold = 0xf3ac39;
function place(parent: Object3D, mesh: Mesh, x: number, y: number, z: number) {
  mesh.position.set(x,y,z);
  parent.add(mesh);
  return mesh;
}
function finish(color: number) {
  return new MeshStandardMaterial({ color, roughness: .36, metalness: .065 });
}
function box(parent: Object3D, color: number, w: number, h: number, d: number, radius: number, x=0,y=0,z=0) {
  return place(parent,new Mesh(new RoundedBoxGeometry(w,h,d,3,radius),finish(color)),x,y,z);
}
function bead(parent: Object3D, color: number, x: number, y: number, z: number, w: number, h=w, depth=w) {
  const mesh = place(parent,new Mesh(new SphereGeometry(1,28,20),finish(color)),x,y,z);
  mesh.scale.set(w,h,depth);
  return mesh;
}
function stroke(parent: Object3D, color: number, r: number, points: number[][]) {
  const path = new CatmullRomCurve3(points.map(([x,y,z]) => new Vector3(x,y,z)));
  parent.add(new Mesh(new TubeGeometry(path,20,r,12,false),finish(color)));
  for (const {x,y,z} of [path.points[0],path.points[path.points.length-1]]) bead(parent,color,x,y,z,r);
}
function disc(parent: Object3D, color: number, radius: number, depth: number, y=0) {
  return place(parent,new Mesh(new CylinderGeometry(radius,radius,depth,64),finish(color)),0,y,0);
}

export function ghost() {
  const group = new Group();
  // Round the skirt over the edge and ripple the hem in seven folds.
  const profile = [new Vector2(0,-.72)];
  for(let i=0;i<=12;i++) {
    const a=i*Math.PI/12;
    profile.push(new Vector2(.67-.12*Math.cos(a),-.74-.12*Math.sin(a)));
  }
  for(let i=1;i<=22;i++) {
    const t=i/22;
    profile.push(new Vector2(.715+.075*(1-t)**2, -.74+.88*t));
  }
  for(let i=1;i<=32;i++) {
    const a=i*Math.PI/64;
    profile.push(new Vector2(.715*Math.cos(a),.14+.715*Math.sin(a)));
  }
  const geometry = new LatheGeometry(profile,112);
  const p=geometry.attributes.position;
  for(let i=0;i<p.count;i++) {
    const x=p.getX(i), y=p.getY(i), z=p.getZ(i);
    const t=Math.max(0,-y/.9);
    const wave=Math.cos(7*Math.atan2(x,z))*t*t;
    p.setXYZ(i,x*(1+.052*wave),y-.092*wave*Math.min(1,Math.hypot(x,z)*2),z*(1+.052*wave));
  }
  geometry.computeVertexNormals();
  group.add(new Mesh(geometry,finish(blue)));
  for(const side of [-1,1]) {
    bead(group,paper,side*.24,.095,.678,.084,.16,.058);
    const arm=bead(group,blue,side*.825,side===1?-.05:-.255,.04,.145,.34,.175);
    arm.name=side===1?"wave":"rest";
    arm.rotation.z=side===1?-.75:-.98;
  }
  return group;
}

export function payment() {
  const g = new Group();
  box(g,blue,1.96,1.29,.18,.09);
  box(g,gold,.42,.31,.055,.026,-.55,.1,.104);
  for (const x of [-.62,-.48]) box(g,0xbe7622,.018,.29,.01,.004,x,.1,.134);
  box(g,0xbe7622,.4,.016,.008,.003,-.55,.1,.134);
  for(let i=0;i<4;i++) box(g,paper,.3,.057,.032,.015,-.6+i*.4,-.31,.09);
  bead(g,0x92b6ff,.47,.31,.09,.145,.145,.032);
  bead(g,paper,.625,.31,.115,.145,.145,.026);
  return g;
}

export function record() {
  const g=new Group();
  box(g,paper,1.32,1.65,.17,.08);
  box(g,blue,.67,.22,.11,.05,0,.77,.08);
  bead(g,blue,0,.32,.095,.154,.154,.047);
  box(g,blue,.52,.13,.07,.035,0,.06,.09);
  for(let i=0;i<3;i++) box(g,0x8998c6,i===2?.61:.89,.055,.03,.013,i===2?-.14:0,-.22-.16*i,.09);
  return g;
}

export function database() {
  const g = new Group();
  for(let i=0;i<3;i++) {
    const layer=new Group();
    disc(layer,deep,.693,.38);
    disc(layer,blue,.73,.31,.035);
    disc(layer,0x728cfb,.70,.025,.195);
    bead(layer,paper,.16,.04,.706,.049);
    bead(layer,mint,.37,.04,.62,.049);
    layer.position.y=(i-1)*.45;
    g.add(layer);
  }
  return g;
}

export function seal(ok=true) {
  const g=new Group();
  const color=ok?mint:0xd64437;
  disc(g,color,.79,.24).rotation.x=Math.PI/2;
  const rim=disc(g,ok?0x73dbac:0xff9980,.803,.055);
  rim.rotation.x=Math.PI/2;
  rim.position.z=-.04;
  if(ok) {
    stroke(g,paper,.082,[[-.355,.005,.143],[-.112,-.22,.143]]);
    stroke(g,paper,.082,[[-.112,-.22,.143],[.37,.257,.143]]);
  } else {
    stroke(g,paper,.083,[[0,.337,.142],[0,-.055,.142]]);
    bead(g,paper,0,-.31,.142,.094);
  }
  return g;
}

function receipt() {
  const g = new Group();
  box(g,paper,1.25,1.72,.16,.08);
  box(g,mint,.92,.19,.06,.03,0,.56,.08);
  for (let i=0;i<3;i++) {
    box(g,deep,.52,.063,.045,.022,-.19,.21-i*.21,.09);
    box(g,blue,.2,.063,.045,.022,.32,.21-i*.21,.09);
  }
  box(g,gold,.9,.085,.055,.026,0,-.52,.09);
  return g;
}

function refund() {
  const g = new Group();
  disc(g,gold,.83,.29).rotation.x=Math.PI/2;
  const face=disc(g,0xffd56b,.7,.06);
  face.rotation.x=Math.PI/2;
  face.position.z=.15;
  stroke(g,deep,.065,[[-.36,.25,.18],[.27,.25,.18],[.37,0,.18],[.27,-.25,.18],[-.2,-.25,.18]]);
  for (const y of [.05,.45]) stroke(g,deep,.065,[[-.36,.25,.18],[-.16,y,.18]]);
  return g;
}

function envelope() {
  const g = new Group();
  box(g,paper,1.8,1.2,.2,.1);
  for(const x of [-.8,.8]) stroke(g,blue,.049,[[x,.48,.106],[0,-.06,.106]]);
  bead(g,gold,0,-.065,.12,.138,.138,.04);
  return g;
}
function bag() {
  const g = new Group();
  box(g,blue,1.4,1.2,.63,.12,0,-.13);
  stroke(g,gold,.075,[[-.36,.35,0],[-.27,.71,0],[0,.83,0],[.27,.71,0],[.36,.35,0]]);
  box(g,paper,.62,.095,.04,.02,0,-.1,.315);
  return g;
}

export function stepModel(type: string) {
  switch(type) {
    case "issue": return seal(false);
    case "payment": return payment();
    case "receipt": return receipt();
    case "refund": return refund();
    case "bag": return bag();
    case "seal": return seal();
    case "database": return database();
    case "mail": return envelope();
    default: return record();
  }
}
