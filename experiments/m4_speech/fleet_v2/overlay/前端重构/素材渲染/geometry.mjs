// 读取项目自带的 Gazebo 网格，并提供光线求交。render.mjs 与 bake.mjs 共用。
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join,dirname} from 'node:path';
export const root=join(dirname(fileURLToPath(import.meta.url)),'../../RescueBot-HRI/fleet');
export const norm=v=>{const l=Math.hypot(...v)||1;return v.map(x=>x/l)};
export const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
export const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
export const lin=h=>[16,8,0].map(s=>((parseInt(h,16)>>s&255)/255)**2.2);
export const base=Object.fromEntries([...readFileSync(join(root,'art/build_scenery.py'),'utf8').split('COLORS = dict(')[1].split('\n)')[0].matchAll(/(\w+)='(\w{6})'/g)].map(m=>[m[1],m[2]]));
// 设备渲染用更高的明度，避免履带在深色界面里糊成一团。
export const studio={...base,charcoal:'3f4b57',zinc:'b9c4cc',steel:'5f6e7a',black:'2c363f',rubber:'323c45',lamp:'fff6dc',white:'fbfaf4',siren:'ff3b30',race:'0fa58c',hazard:'2b68dd',orange:'f2600c',signal:'ff7420',marine:'eceee9',window:'5fd4ff',amber:'f2b340',glass:'17394a'};
export function load(name,pal){
  const x=readFileSync(join(root,'art/industrial_park/meshes',name+'.dae'),'utf8');
  const v=x.match(/id="pos-data"[^>]*>([^<]+)/)[1].trim().split(/\s+/).map(Number),out=[];
  for(const m of x.matchAll(/<triangles material="sym-(\w+)"[^>]*>.*?<p>([^<]+)<\/p>/gs)){
    if(m[1]==='ground')continue;
    const p=m[2].trim().split(/\s+/).map(Number),c=lin(pal[m[1]]);
    for(let i=0;i<p.length;i+=6)out.push({p:[0,2,4].map(k=>v.slice(p[i+k]*3,p[i+k]*3+3)),c,mat:m[1]});
  }
  return out;
}
export function bvh(tr){
  const n=tr.length,cen=tr.map(t=>[0,1,2].map(a=>(t.p[0][a]+t.p[1][a]+t.p[2][a])/3)),idx=tr.map((_,i)=>i),nodes=[];
  const build=(i,j)=>{
    const mn=[1e9,1e9,1e9],mx=[-1e9,-1e9,-1e9];
    for(let k=i;k<j;k++)for(const q of tr[idx[k]].p)for(let a=0;a<3;a++){if(q[a]<mn[a])mn[a]=q[a];if(q[a]>mx[a])mx[a]=q[a]}
    const id=nodes.length,node={mn,mx,l:-1,r:-1,i,j};nodes.push(node);
    if(j-i>4){
      const s=[0,1,2].map(a=>mx[a]-mn[a]),a=s.indexOf(Math.max(...s));
      const part=idx.slice(i,j).sort((p,q)=>cen[p][a]-cen[q][a]);for(let k=0;k<part.length;k++)idx[i+k]=part[k];
      const m=(i+j)>>1;node.l=build(i,m);node.r=build(m,j);
    }
    return id;
  };
  build(0,n);
  const B=new Float64Array(nodes.length*6),L=new Int32Array(nodes.length*4),T=new Float64Array(n*9),order=new Int32Array(idx);
  nodes.forEach((o,k)=>{B.set([...o.mn,...o.mx],k*6);L.set([o.l,o.r,o.i,o.j],k*4)});
  idx.forEach((t,k)=>{const [a,b,c]=tr[t].p;T.set([...a,b[0]-a[0],b[1]-a[1],b[2]-a[2],c[0]-a[0],c[1]-a[1],c[2]-a[2]],k*9)});
  return {B,L,T,order};
}
export function tracer({B,L,T}){
  const st=new Int32Array(96);let best=0;
  const f=(ox,oy,oz,dx,dy,dz,max,any)=>{
    const ix=1/(dx||1e-12),iy=1/(dy||1e-12),iz=1/(dz||1e-12);let sp=1,hit=-1;st[0]=0;best=max;
    while(sp){
      const n=st[--sp],b=n*6;
      const x1=(B[b]-ox)*ix,x2=(B[b+3]-ox)*ix,y1=(B[b+1]-oy)*iy,y2=(B[b+4]-oy)*iy,z1=(B[b+2]-oz)*iz,z2=(B[b+5]-oz)*iz;
      const lo=Math.max(0,Math.min(x1,x2),Math.min(y1,y2),Math.min(z1,z2)),hi=Math.min(best,Math.max(x1,x2),Math.max(y1,y2),Math.max(z1,z2));
      if(lo>hi)continue;
      const l=n*4;
      if(L[l]>=0){st[sp++]=L[l];st[sp++]=L[l+1];continue}
      for(let k=L[l+2];k<L[l+3];k++){
        const t=k*9,ex=T[t+3],ey=T[t+4],ez=T[t+5],fx=T[t+6],fy=T[t+7],fz=T[t+8];
        const px=dy*fz-dz*fy,py=dz*fx-dx*fz,pz=dx*fy-dy*fx,det=ex*px+ey*py+ez*pz;
        if(Math.abs(det)<1e-12)continue;
        const q=1/det,tx=ox-T[t],ty=oy-T[t+1],tz=oz-T[t+2],u=(tx*px+ty*py+tz*pz)*q;
        if(u<0||u>1)continue;
        const qx=ty*ez-tz*ey,qy=tz*ex-tx*ez,qz=tx*ey-ty*ex,v=(dx*qx+dy*qy+dz*qz)*q;
        if(v<0||u+v>1)continue;
        const d=(fx*qx+fy*qy+fz*qz)*q;
        if(d>1e-5&&d<best){best=d;hit=k;if(any)return k}
      }
    }
    return hit;
  };
  f.t=()=>best;return f;
}
let seed=1;export const reseed=v=>{seed=v};const rnd=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return (seed>>>0)/4294967296};
export const ball=()=>{const z=rnd()*2-1,a=6.2831853*rnd(),r=Math.sqrt(1-z*z);return [r*Math.cos(a),r*Math.sin(a),z]};
