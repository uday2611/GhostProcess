// Offline 3D mascot renderer. Run with Node 22+ to update src/agent.png.
// A rounded body with a scalloped hem, two flippers and porcelain eyes.
import { crc32, deflateSync } from "node:zlib";
import { writeFileSync } from "node:fs";
const size = 420;
const pixels = Buffer.alloc(size * (size * 4 + 1));
const { max, min, abs, hypot, cos, atan2, pow } = Math;
function union(a,b,k) {
  return min(a,b) - pow(max(0,k-abs(a-b)),2)/(4*k);
}
function surface(x,y,z) {
  const hem = .70 + .103 * cos(7 * atan2(x,z)) * max(0, y) * min(1, hypot(x,z)*2);
  const side = hypot(x, z, min(0,y+.16)) - .76 - .105*max(0,y+.12)**2;
  const bottom = y - hem;
  const body = min(max(side,bottom),0) + hypot(max(side+.16,0),max(bottom+.16,0)) - .16;
  const arm = abs(x)-.83;
  const hand = hypot(.55*arm, y-.19+(x>0 ? .8 : -.34)*arm,z-.17) - .155;
  return union(body,hand,.095);
}
function sample(u,v) {
  const x0 = u*.991-v*.13, y = u*.13+v*.991;
  let x,z,depth=1.34;
  for(let i=0;i<100;i++) {
    x=x0*.98+depth*.199;
    z=depth*.98-x0*.199;
    const d=surface(x,y,z);
    if(d<.00015) break;
    depth-=d*.49;
    if(depth < -1.3 || i===99) return;
  }
  const eps=.0005;
  const dx=surface(x+eps,y,z)-surface(x-eps,y,z);
  const dy=surface(x,y+eps,z)-surface(x,y-eps,z);
  const dz=surface(x,y,z+eps)-surface(x,y,z-eps);
  const n=hypot(dx,dy,dz);
  const a=dx/n,b=dy/n,c=dz/n;
  const light=max(0,-.32*a-.74*b+.59*c);
  const shine=pow(max(0,-.1*a-.49*b+.866*c),32);
  const glow=pow(max(0,1-max(0,.199*a+.98*c)),2.7);
  const rim=pow(max(0,.88*a-.46*b+.10*c),5);
  const eye=hypot(abs(x)-.238,max(0,abs(y+.11)-.071));
  if(eye<.086 && z>.52) {
    const edge=pow(eye/.086,4);
    return [255-edge*44,255-edge*34,255-edge*5];
  }
  const shade = .68+.32*min(1,surface(x+.16*a,y+.16*b,z+.16*c)/.16);
  const gloss=55*shine+77*glow+88*rim;
  return [21+40*light+gloss,34+67*light+gloss,127+126*light+gloss].map(v=>v*shade);
}
for(let j=0;j<size;j++) for(let i=0;i<size;i++) {
  const offset=j*(4*size+1)+1+i*4;
  const rgba=[0,0,0,0];
  for(const du of [.25,.75]) for(const dv of [.25,.75]) {
    const color=sample(((i+du)/size-.5)*2.46,((j+dv)/size-.5)*2.46-.05);
    if(!color) continue;
    color.forEach((v,k)=>rgba[k]+=v);
    rgba[3]++;
  }
  for(let k=0;k<3;k++) pixels[offset+k]=Math.min(255,Math.round(rgba[k]/rgba[3]));
  pixels[offset+3]=Math.round(255*rgba[3]/4);
}
function uint(value) {
  const bytes=Buffer.alloc(4);
  bytes.writeUInt32BE(value);
  return bytes;
}
function chunk(type,data=Buffer.alloc(0)) {
  const body=Buffer.concat([Buffer.from(type),data]);
  return Buffer.concat([uint(data.length),body,uint(crc32(body))]);
}
writeFileSync(new URL("./src/agent.png",import.meta.url),Buffer.concat([
  Buffer.from("89504e470d0a1a0a","hex"),
  chunk("IHDR",Buffer.concat([uint(size),uint(size),Buffer.from([8,6,0,0,0])])),
  chunk("IDAT",deflateSync(pixels)),chunk("IEND"),
]));
