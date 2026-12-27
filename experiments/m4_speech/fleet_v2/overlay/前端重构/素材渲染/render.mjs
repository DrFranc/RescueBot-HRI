// 离线渲染前端素材，全部来自项目自带的 Gazebo 网格。无外部依赖，node render.mjs <输出目录> <任务> [质量]
// 任务 ortho 园区正射影像 | uav g1 g2 设备渲染图。输出 .raw 与 .json，由 pack.py 压成最终文件。
import {Worker,isMainThread,workerData,parentPort} from 'node:worker_threads';
import {writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import os from 'node:os';
import {norm,dot,cross,base,studio,load,bvh,tracer,ball,reseed} from './geometry.mjs';
import {whole} from './models.mjs';
const jobs={
  ortho(q){
    const S=50,AA=q>1?3:2,tr=['perimeter','office','warehouse','salvage','pipeyard','steelwork'].flatMap(n=>load(n,base));
    return {W:50*S,H:40*S,tr,S,AA,n:q>1?20:8,ortho:true};
  },
  // 只渲染地面层，供三维沙盘使用。建筑只投下阴影，不出现在贴图里。
  ground(q){return {...jobs.ortho(q),flat:true}},
  ...Object.fromEntries(['uav','g1','g2'].map(id=>[id,q=>{
    const air=id==='uav',tr=whole(id),eye=norm(air?[.42,-1,.82]:[.86,-1,.62]);
    const ex=norm([-eye[1],eye[0],0]),ey=norm(cross(eye,ex));
    let b=[1e9,-1e9,1e9,-1e9];for(const t of tr)for(const p of t.p){const u=dot(p,ex),v=dot(p,ey);b=[Math.min(b[0],u),Math.max(b[1],u),Math.min(b[2],v),Math.max(b[3],v)]}
    const W=760,s=(b[1]-b[0])*1.05/W,H=Math.ceil((b[3]-b[2])*1.07/s);
    return {W,H,tr,eye,ex,ey,s,cx:(b[0]+b[1])/2,cy:(b[2]+b[3])/2,AA:q>1?3:2,n:q>1?28:10,air};
  }])),
};
if(isMainThread){
  const [,,out,job,q='1']=process.argv,n=Math.min(12,os.cpus().length-4),t0=Date.now(),parts=[];
  const {W,H}=jobs[job](+q);let left=n;
  for(let k=0;k<n;k++){const w=new Worker(fileURLToPath(import.meta.url),{workerData:{job,q:+q,k,n}});
    w.on('message',m=>{parts.push(m)});w.on('error',e=>{throw e});
    w.on('exit',()=>{if(--left)return;const img=Buffer.alloc(W*H*4);
      for(const p of parts)for(const [y,row] of p)img.set(row,y*W*4);
      writeFileSync(join(out,job+'.raw'),img);writeFileSync(join(out,job+'.json'),JSON.stringify({W,H}));console.log(job,W,H,((Date.now()-t0)/1000).toFixed(1)+'s')})}
}else{
  const {job,q,k,n}=workerData,J=jobs[job](q),{W,H,tr}=J,acc=bvh(tr),hit=tracer(acc),rows=[];
  const N=tr.map(t=>norm(cross([0,1,2].map(a=>t.p[1][a]-t.p[0][a]),[0,1,2].map(a=>t.p[2][a]-t.p[0][a]))));
  // 倒角。靠近棱边时把法线转向相邻面，棱线会自然亮起来。
  const kk=(a,b)=>a.map(c=>c.toFixed(4)).join()+'|'+b.map(c=>c.toFixed(4)).join(),edge=new Map();
  if(!J.ortho)tr.forEach((t,i)=>{for(let e=0;e<3;e++)edge.set(kk(t.p[e],t.p[(e+1)%3]),N[i])});
  const rimE=J.ortho?[]:tr.map((t,i)=>[0,1,2].map(e=>{const a=t.p[e],b=t.p[(e+1)%3],m=edge.get(kk(b,a));return m&&dot(m,N[i])<.99?{o:a,s:norm(cross(N[i],norm(b.map((c,q)=>c-a[q])))),m}:null}).filter(Boolean));
  const bevel=(i,p,w)=>{let nn=[...N[i]];for(const e of rimE[i]){const d=Math.abs((p[0]-e.o[0])*e.s[0]+(p[1]-e.o[1])*e.s[1]+(p[2]-e.o[2])*e.s[2]),f=Math.max(0,1-d/w)**1.5;nn=nn.map((c,q)=>c+e.m[q]*f)}return norm(nn)};
  // 曲面按重心坐标插值法线
  const smooth=(T,p)=>{const [a,b,c]=T.p,s=(u,v)=>u.map((x,q)=>x-v[q]),A=s(b,a),B=s(c,a),D=s(p,a),aa=dot(A,A),ab=dot(A,B),bb=dot(B,B),da=dot(D,A),db=dot(D,B),m=aa*bb-ab*ab||1,v=(bb*da-ab*db)/m,w=(aa*db-ab*da)/m;return norm([0,1,2].map(q=>T.n[0][q]*(1-v-w)+T.n[1][q]*v+T.n[2][q]*w))};
  const ao=(p,nn,cnt,len)=>{let o=0;for(let i=0;i<cnt;i++){const b=ball(),d=norm([b[0]+nn[0],b[1]+nn[1],b[2]+nn[2]]);if(hit(p[0]+nn[0]*2e-3,p[1]+nn[1]*2e-3,p[2]+nn[2]*2e-3,...d,len,false)>=0)o+=1-Math.sqrt(hit.t()/len)}return 1-o/cnt};
  const lampv=(p,nn,l,size,cnt)=>{if(dot(nn,l)<=0)return 0;let o=0;for(let i=0;i<cnt;i++){const b=ball(),d=norm([l[0]+b[0]*size,l[1]+b[1]*size,l[2]+b[2]*size]);if(hit(p[0]+nn[0]*2e-3,p[1]+nn[1]*2e-3,p[2]+nn[2]*2e-3,...d,60,true)<0)o++}return o/cnt};
  const sun=norm([-.4,-.55,.8]),keyL=norm([.35,-.9,1.5]),rimL=norm([-.75,.7,.55]),fillL=norm([1.2,-.2,.35]);
  for(let y=k;y<H;y+=n){
    const row=new Uint8Array(W*4);reseed((y+7)*48271|1);
    for(let x=0;x<W;x++){
      let r=0,g=0,b=0,a=0;
      for(let s=0;s<J.AA*J.AA;s++){
        const u=x+(s%J.AA+.5)/J.AA,v=y+((s/J.AA|0)+.5)/J.AA;
        if(J.ortho){
          const wx=u/J.S-25,wy=20-v/J.S,h=J.flat?-1:hit(wx,wy,40,0,0,-1,60,false);
          const top=h>=0&&hit.t()<39.99,p=[wx,wy,top?40-hit.t():.003],i=top?acc.order[h]:-1;
          let nn=top?N[i]:[0,0,1];if(nn[2]<0)nn=nn.map(c=>-c);
          const o=ao(p,nn,J.n,top?1.6:2.4),d=Math.max(0,dot(nn,sun))*lampv(p,nn,sun,.05,3);
          // 地面只写入光照系数，贴图在 pack.py 里相乘。alpha 255 为构筑物，128 为地面。
          if(top){const c=tr[i].c,l=[.30,.34,.40],e=1.05*d,h2=1+Math.min(p[2],6)*.035;r+=c[0]*(l[0]*o+e)*h2;g+=c[1]*(l[1]*o+e*.95)*h2;b+=c[2]*(l[2]*o+e*.86)*h2;a+=1}
          else{const e=.42+.58*lampv(p,[0,0,1],sun,.05,2);const m=(.35+.65*o)*e;r+=m;g+=m;b+=m*1.02;a+=.5}
          continue;
        }
        const U=(u-W/2)*J.s+J.cx,V0=(H/2-v)*J.s+J.cy,o=[0,1,2].map(c=>J.ex[c]*U+J.ey[c]*V0+J.eye[c]*4),h=hit(...o,-J.eye[0],-J.eye[1],-J.eye[2],9,false);
        if(h<0)continue;
        const t=hit.t(),p=o.map((c,i)=>c-J.eye[i]*t),i=acc.order[h],T=tr[i];let nn=T.n?smooth(T,p):bevel(i,p,.004);if(dot(nn,J.eye)<0)nn=nn.map(c=>-c);
        const alb=T.c;
        const oc=ao(p,nn,J.n,.34),kv=lampv(p,nn,keyL,.32,8),rv=lampv(p,nn,rimL,.2,5),fv=lampv(p,nn,fillL,.35,4);
        const kd=dot(nn,keyL)*kv,rd=Math.max(0,dot(nn,rimL))*rv,fd=Math.max(0,dot(nn,fillL))*fv,up=.5+.5*nn[2];
        const metal={steel:.34,zinc:.4,amber:.4,window:.8,glass:1.1,lamp:.3}[T.mat]??.12;
        const rf=[0,1,2].map(c=>nn[c]*2*dot(nn,J.eye)-J.eye[c]),gl=(l,e,w)=>w*Math.max(0,dot(rf,l))**e;
        const spec=metal*(gl(keyL,22,1.6)*kv+gl(rimL,14,1.8)*rv+gl(fillL,16,1)*fv)+.10*(1-Math.max(0,dot(nn,J.eye)))**3;
        const em=T.mat==='lamp'?.7:T.mat==='siren'?.4:T.mat==='window'?.35:0;
        const L=[.20+.10*up,.235+.115*up,.29+.13*up].map((c,q)=>c*oc+[.86,.82,.76][q]*kd+[.62,.78,1.0][q]*rd*1.35+[.5,.55,.62][q]*fd*.6+em);
        r+=alb[0]*L[0]+spec*.9;g+=alb[1]*L[1]+spec*.96;b+=alb[2]*L[2]+spec;a+=1;
      }
      const m=J.AA*J.AA,cov=J.ortho?m:Math.max(a,1e-6),enc=c=>{c=Math.max(0,c/cov);c=c>.72?.72+.28*(1-Math.exp(-(c-.72)/.28)):c;return Math.round(255*c**(1/2.2))};
      row.set([enc(r),enc(g),enc(b),Math.round(255*a/m)],x*4);
    }
    rows.push([y,row]);
  }
  parentPort.postMessage(rows);
}
