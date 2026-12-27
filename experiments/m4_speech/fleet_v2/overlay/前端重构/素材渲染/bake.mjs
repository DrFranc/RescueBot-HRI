// 为三维沙盘烘焙几何。node bake.mjs <输出目录>
// 全部来自仿真网格：量化顶点、材质编号、环境光遮蔽，以及用于初扫线框的棱边。
import {writeFileSync,readFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';
import {deflateRawSync} from 'node:zlib';
import {norm,dot,cross,base,studio,load,bvh,tracer,ball,reseed} from './geometry.mjs';
import {ugv,run,arm,uav,prop,PITCH} from './models.mjs';
const out=process.argv[2],Q=1200,mats=[],pal=[],t0=Date.now();
// 园区网格不变时沿用上次结果，只重烘设备。加 all 参数则全部重做。
const cache=join(out,'site.cache'),keep=existsSync(cache+'.json')&&process.argv[3]!=='all'&&JSON.parse(readFileSync(cache+'.json'));
if(keep){mats.push(...keep.mats);pal.push(...keep.pal)}
const matId=(m,p)=>{const k=m+p[m];let i=mats.indexOf(k);if(i<0){i=mats.push(k)-1;pal.push(p[m]+(['lamp','siren'].includes(m)?'1':['window','glass'].includes(m)?'2':['steel','zinc'].includes(m)?'3':'0'))}return i};
const sub=(a,b)=>a.map((c,i)=>c-b[i]),mid=(a,b)=>a.map((c,i)=>(c+b[i])/2),len=a=>Math.hypot(...a);
// 大三角形细分后，顶点上的遮蔽才足够细腻。
const split=(t,max,o)=>{const e=[0,1,2].map(i=>len(sub(t.p[i],t.p[(i+1)%3]))),i=e.indexOf(Math.max(...e));
  if(e[i]<=max){o.push(t);return o}
  const a=t.p[i],b=t.p[(i+1)%3],c=t.p[(i+2)%3],m=mid(a,b);split({...t,p:[a,m,c]},max,o);return split({...t,p:[m,b,c]},max,o)};
function pack(tris,palette,{max,rays,range,floor}){
  const src=tris.filter(t=>len(cross(sub(t.p[1],t.p[0]),sub(t.p[2],t.p[0])))>1e-7);
  const hit=tracer(bvh(src)),tr=[];for(const t of src)split(t,max,tr);
  const buf=Buffer.alloc(tr.length*36),seen=new Map();let o=0;reseed(12345);
  for(const t of tr){
    const n=norm(cross(sub(t.p[1],t.p[0]),sub(t.p[2],t.p[0]))),c=t.p[0].map((_,i)=>(t.p[0][i]+t.p[1][i]+t.p[2][i])/3),id=matId(t.mat,palette);
    for(const p of t.p){
      const k=p.map(v=>v.toFixed(2))+'|'+n.map(v=>v.toFixed(0));let ao=seen.get(k);
      if(ao==null){
        const q=p.map((v,i)=>v+(c[i]-v)*Math.min(.3,.04/(len(sub(c,p))||1))+n[i]*.004);let s=0;
        for(let i=0;i<rays;i++){const b=ball(),d=norm([b[0]+n[0],b[1]+n[1],b[2]+n[2]]);
          let h=hit(...q,...d,range,false)>=0?hit.t():range;
          if(floor&&d[2]<0)h=Math.min(h,Math.max(0,-q[2]/d[2]));      // 地面同样会遮光
          if(h<range)s+=1-Math.sqrt(h/range)}
        ao=1-s/rays;seen.set(k,ao);
      }
      p.forEach((v,i)=>buf.writeInt16LE(Math.max(-32767,Math.min(32767,Math.round(v*Q))),o+i*2));
      buf[o+6]=id;buf[o+7]=Math.round(255*Math.max(0,Math.min(1,ao)));(t.n?t.n[t.p.indexOf(p)]:n).forEach((v,i)=>buf.writeInt8(Math.round(v*127),o+8+i));o+=12;
    }
  }
  return {buf,n:tr.length*3,src};
}
function edges(src,min){
  const m=new Map(),key=p=>p.map(v=>v.toFixed(3)).join();
  for(const t of src){const n=norm(cross(sub(t.p[1],t.p[0]),sub(t.p[2],t.p[0])));
    for(let i=0;i<3;i++){const a=t.p[i],b=t.p[(i+1)%3],k=[key(a),key(b)].sort().join('|');(m.get(k)||m.set(k,{a,b,n:[]}).get(k)).n.push(n)}}
  const l=[...m.values()].filter(e=>len(sub(e.a,e.b))>min&&(e.n.length<2||dot(e.n[0],e.n[1])<.6));
  const buf=Buffer.alloc(l.length*16);let o=0;
  for(const e of l)for(const p of [e.a,e.b]){p.forEach((v,i)=>buf.writeInt16LE(Math.max(-32767,Math.min(32767,Math.round(v*Q))),o+i*2));o+=8}
  return {buf,n:l.length*2};
}
const parts={},chunks=[];let at=0;
const add=(name,{buf,n})=>{parts[name]=[at,n];chunks.push(buf);at+=buf.length};
if(keep){const b=readFileSync(cache+'.bin');let o=0;for(const [k,l,n] of keep.list){add(k,{buf:b.subarray(o,o+l),n});o+=l}}
else{
  const site=['perimeter','office','warehouse','salvage','pipeyard','steelwork'].flatMap(n=>load(n,base))
    .filter(t=>t.p.every(p=>Math.abs(p[0])<26&&Math.abs(p[1])<21));   // 园区以外的配景不进沙盘
  const s=pack(site,base,{max:2.2,rays:72,range:2.6,floor:true}),b=pack(load('block',base),base,{max:.8,rays:48,range:.8,floor:true}),e=edges(s.src,.42);
  add('site',s);add('block',b);
  writeFileSync(cache+'.bin',Buffer.concat([s.buf,b.buf,e.buf]));writeFileSync(cache+'.json',JSON.stringify({mats,pal,list:[['site',s.buf.length,s.n],['block',b.buf.length,b.n],['edges',e.buf.length,e.n]]}));
  add('edges',e);
}
const o={max:9,rays:56,range:.32},a=arm();
add('g1',pack(ugv('race',1),studio,o));add('g2',pack(ugv('hazard',2),studio,o));
for(let i=0;i<4;i++)add('run'+i,pack(run(i/4),studio,{...o,rays:24}));
add('arm_base',pack(a.base,studio,o));add('arm_tip',pack(a.tip,studio,o));
add('uav',pack(uav(),studio,{...o,range:.2}));add('prop',pack(prop(),studio,{...o,rays:16,range:.1}));
const raw=Buffer.concat(chunks),z=deflateRawSync(raw,{level:9});
writeFileSync(join(out,'scene.bin'),z);writeFileSync(join(out,'scene.json'),JSON.stringify({q:Q,pitch:PITCH.m,parts,pal}));
console.log('三角形',Object.fromEntries(Object.entries(parts).map(([k,v])=>[k,v[1]/3|0])),'原始',raw.length>>10,'KB 压缩',z.length>>10,'KB 材质',pal.length,((Date.now()-t0)/1000).toFixed(1)+'s');
