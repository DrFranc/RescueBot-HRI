// 设备精细模型，程序化生成。外形包络、激光平面(0.47 m)、相机位(0.74 m)和推板位置与 Gazebo 模型一致。
// 每个三角形为 {p:[3 点], n:[3 法线]?, mat, c}，坐标系：x 朝前，y 朝左，z 朝上，单位米。
import {norm,cross,lin,studio} from './geometry.mjs';
const sub=(a,b)=>a.map((v,i)=>v-b[i]),add=(a,b,k=1)=>a.map((v,i)=>v+b[i]*k);
class Kit{
  constructor(){this.t=[]}
  tri(mat,a,b,c,n){const m=cross(sub(b,a),sub(c,a));if(Math.hypot(...m)<1e-10)return;this.t.push({p:[a,b,c],mat,c:lin(studio[mat]),...(n?{n}:{})})}
  quad(mat,a,b,c,d,n){this.tri(mat,a,b,c,n&&[n[0],n[1],n[2]]);this.tri(mat,a,c,d,n&&[n[0],n[2],n[3]])}
  // 倒角长方体，rot 为绕 y 轴俯仰和绕 z 轴偏航
  box(mat,[x,y,z],[w,d,h],{b=Math.min(w,d,h)*.16,pitch=0,yaw=0}={}){
    const cp=Math.cos(pitch),sp=Math.sin(pitch),cy=Math.cos(yaw),sy=Math.sin(yaw),X=w/2,Y=d/2,Z=h/2;
    const T=([i,j,k])=>{const a=i*cp+k*sp,c=-i*sp+k*cp;return [x+a*cy-j*sy,y+a*sy+j*cy,z+c]};
    const face=(ax,s)=>{const o=[X,Y,Z],u=(ax+1)%3,v=(ax+2)%3,P=(i,j)=>{const q=[0,0,0];q[ax]=s*o[ax];q[u]=i*(o[u]-b);q[v]=j*(o[v]-b);return T(q)},L=[P(-1,-1),P(1,-1),P(1,1),P(-1,1)];s>0?this.quad(mat,...L):this.quad(mat,...L.reverse())};
    for(const a of [0,1,2])for(const s of [-1,1])face(a,s);
    if(b<=0)return this;
    const E=(s,ax)=>{const q=s.map((v,i)=>v*([X,Y,Z][i]-(i===ax?0:b)));return T(q)};
    for(const [u,v] of [[0,1],[1,2],[2,0]])for(const i of [-1,1])for(const j of [-1,1]){
      const w3=3-u-v,m=k=>{const s=[0,0,0];s[u]=i;s[v]=j;s[w3]=k;return s};
      const L=[E(m(-1),u),E(m(-1),v),E(m(1),v),E(m(1),u)];i*j>0?this.quad(mat,...L):this.quad(mat,...L.reverse());
    }
    for(const i of [-1,1])for(const j of [-1,1])for(const k of [-1,1]){const L=[E([i,j,k],0),E([i,j,k],1),E([i,j,k],2)];i*j*k>0?this.tri(mat,...L):this.tri(mat,...L.reverse())}
    return this;
  }
  // 沿 xz 轮廓挤出，两侧倒角
  hull(mat,poly,y0,y1,b=.012){
    const n=poly.length,mx=poly.reduce((s,p)=>s+p[0],0)/n,mz=poly.reduce((s,p)=>s+p[1],0)/n;
    const area=poly.reduce((s,p,i)=>{const q=poly[(i+1)%n];return s+p[0]*q[1]-q[0]*p[1]},0),L=area>0?poly:[...poly].reverse();
    const at=(i,y,k)=>{const p=L[(i+n)%n],l=Math.hypot(p[0]-mx,p[1]-mz)||1;return [p[0]-(p[0]-mx)/l*k,y,p[1]-(p[1]-mz)/l*k]};
    const rows=[[y0,b],[y0+b,0],[y1-b,0],[y1,b]];
    for(let r=0;r<3;r++)for(let i=0;i<n;i++)this.quad(mat,at(i,...rows[r]),at(i+1,...rows[r]),at(i+1,...rows[r+1]),at(i,...rows[r+1]));
    for(let i=1;i<n-1;i++){this.tri(mat,at(0,y1,b),at(i,y1,b),at(i+1,y1,b));this.tri(mat,at(0,y0,b),at(i+1,y0,b),at(i,y0,b))}
    return this;
  }
  // 绕轴旋转体，profile 为 [半径, 轴向距离]，相邻段夹角小时平滑
  lathe(mat,o,axis,profile,n=20,phase=0){
    const a=norm(axis),h=Math.abs(a[2])>.9?[1,0,0]:[0,0,1],u=norm(cross(h,a)),v=cross(a,u);
    const P=(r,t,i)=>{const q=phase+i/n*2*Math.PI,c=Math.cos(q)*r,s=Math.sin(q)*r;return o.map((w,k)=>w+u[k]*c+v[k]*s+a[k]*t)};
    for(let j=0;j<profile.length-1;j++){
      const [r0,t0,m0]=profile[j],[r1,t1]=profile[j+1],dr=r1-r0,dt=t1-t0,l=Math.hypot(dr,dt)||1;if(l<1e-6)continue;
      const N=i=>{const q=phase+i/n*2*Math.PI,c=Math.cos(q)*dt/l,s=Math.sin(q)*dt/l;return norm(u.map((_,k)=>u[k]*c+v[k]*s-a[k]*dr/l))};
      for(let i=0;i<n;i++)this.quad(m0||mat,P(r0,t0,i),P(r0,t0,i+1),P(r1,t1,i+1),P(r1,t1,i),[N(i),N(i+1),N(i+1),N(i)]);
    }
    return this;
  }
  rod(mat,a,b,r,r1=r,n=12){const d=sub(b,a),l=Math.hypot(...d);return this.lathe(mat,a,d,[[0,0],[r,0],[r1,l],[0,l]],n)}
  pipe(mat,pts,r,n=8,closed=false){
    const m=pts.length,ring=pts.map((p,i)=>{const a=pts[closed?(i-1+m)%m:Math.max(0,i-1)],b=pts[closed?(i+1)%m:Math.min(m-1,i+1)],t=norm(sub(b,a)),h=Math.abs(t[2])>.9?[1,0,0]:[0,0,1],u=norm(cross(h,t)),v=cross(t,u);
      return Array.from({length:n},(_,k)=>{const q=k/n*2*Math.PI,d=u.map((_,c)=>u[c]*Math.cos(q)+v[c]*Math.sin(q));return [add(p,d,r),d]})});
    for(let i=0;i<m-(closed?0:1);i++)for(let k=0;k<n;k++){const A=ring[i],B=ring[(i+1)%m],l=(k+1)%n,q=[A[k],A[l],B[l],B[k]];this.quad(mat,...q.map(x=>x[0]),q.map(x=>x[1]))}
    return this;
  }
  cross(mat,[x,y,z],s,w,h){this.box(mat,[x,y,z],[s,w,h],{b:.002});return this.box(mat,[x,y,z],[w,s,h],{b:.002})}
}
/* 履带：四个轮圆的外包络等距分成 LINKS 节。phase 为走过一节的比例，四个相位循环即连续转动。 */
export const PITCH={},LINKS=44;
const wheels=[[.292,.162,.104],[.196,.078,.062],[-.196,.078,.062],[-.292,.162,.104]];
const belt=(()=>{
  const p=[];for(let i=0;i<1440;i++){const a=i/1440*2*Math.PI,c=Math.cos(a),s=Math.sin(a);let b=null,m=-9;for(const w of wheels){const v=w[0]*c+w[1]*s+w[2];if(v>m){m=v;b=w}}p.push([b[0]+(b[2]+.006)*c,b[1]+(b[2]+.006)*s])}
  const L=[0];for(let i=1;i<=p.length;i++)L.push(L[i-1]+Math.hypot(p[i%p.length][0]-p[i-1][0],p[i%p.length][1]-p[i-1][1]));
  const total=L.at(-1);PITCH.m=total/LINKS;
  return s=>{s=((s%total)+total)%total;let i=1;while(L[i]<s)i++;const a=p[i-1],b=p[i%p.length],k=(s-L[i-1])/(L[i]-L[i-1]||1);return [a[0]+(b[0]-a[0])*k,a[1]+(b[1]-a[1])*k]};
})();
export function run(phase){
  const k=new Kit(),pitch=PITCH.m;
  for(const side of [-1,1]){
    const y=side*.302;
    for(let i=0;i<LINKS;i++){
      const s=-(i+phase)*pitch,a=belt(s-pitch*.46),b=belt(s+pitch*.46),c=[(a[0]+b[0])/2,(a[1]+b[1])/2],pitch_=-Math.atan2(b[1]-a[1],b[0]-a[0]);
      // 指向外侧的法线
      const nx=Math.sin(-pitch_),nz=-Math.cos(-pitch_),l=Math.hypot(b[0]-a[0],b[1]-a[1]);
      k.box('rubber',[c[0],y,c[1]],[l*.94,.142,.013],{pitch:pitch_,b:0});
      for(const [w,o] of [[.056,.038],[.056,-.038]])k.box('black',[c[0]+nx*.011,y+o,c[1]+nz*.011],[l*.4,w,.012],{pitch:pitch_,b:0});
    }
    for(const [x,z,r] of [wheels[0],wheels[3]]){
      const f=[x,y+side*.03,z],ax=[0,side,0];
      k.lathe('steel',[x,y-side*.05,z],ax,[[.02,0],[r*.86,0],[r*.92,.008],[r*.92,.026],[r*.86,.034],[r*.5,.034],[r*.5,.062],[r*.86,.062],[r*.92,.07],[r*.92,.094],[r*.86,.102],[r*.62,.102],[r*.55,.092],[r*.3,.092],[r*.3,.112,'amber'],[r*.22,.12,'amber'],[0,.12]],30);
      for(let i=0;i<15;i++){const q=(i-phase)/15*2*Math.PI;for(const o of [-.034,.032])k.box('zinc',[x+Math.cos(q)*r*.94,y+o*side,z+Math.sin(q)*r*.94],[r*.13,.014,r*.17],{pitch:-q,b:0})}
      for(let i=0;i<5;i++){const q=i/5*2*Math.PI;k.lathe('black',[f[0]+Math.cos(q)*r*.42,y+side*.0425,f[2]+Math.sin(q)*r*.42],ax,[[r*.1,0],[r*.1,.0015],[0,.0015]],8)}
    }
    for(const x of [-.196,-.0653,.0653,.196])
      k.lathe('rubber',[x,y-side*.05,.078],[0,side,0],[[.02,0],[.052,0],[.059,.006],[.059,.034],[.052,.04],[.03,.04],[.03,.058],[.052,.058],[.059,.064],[.059,.09],[.052,.096,'zinc'],[.04,.096,'zinc'],[.036,.088,'steel'],[.02,.088,'zinc'],[.018,.1,'zinc'],[0,.102]],22);
    for(const x of [-.13,.0,.13])k.lathe('steel',[x,y-side*.04,.252],[0,side,0],[[.008,0],[.017,0],[.017,.08],[0,.08]],12);
  }
  return k.t;
}
export function ugv(accent,number){
  const k=new Kit(),A=accent;
  // 底盘与车体
  k.hull('black',[[-.34,.115],[.31,.115],[.39,.19],[.39,.285],[-.38,.285],[-.38,.17]],-.222,.222,.012);
  k.hull(A,[[-.385,.272],[.375,.272],[.408,.297],[.300,.395],[-.352,.395],[-.392,.345]],-.226,.226,.016);
  k.hull('charcoal',[[-.24,.392],[.13,.392],[.10,.412],[-.22,.412]],-.165,.165,.008);
  // 侧面装甲板与接缝螺栓
  for(const s of [-1,1]){
    for(const [x,w] of [[-.26,.17],[-.07,.17],[.12,.17]]){k.box(A,[x,s*.229,.333],[w,.010,.085],{b:.004});for(const i of [-1,1])for(const j of [-1,1])k.lathe('zinc',[x+i*w*.42,s*.233,.333+j*.031],[0,s,0],[[.005,0],[.005,.003],[0,.004]],6)}
    // 挡泥板
    k.box(A,[-.01,s*.305,.297],[.60,.155,.012],{b:.004});
    k.box(A,[.335,s*.305,.278],[.105,.155,.012],{pitch:.42,b:.004});k.box(A,[-.35,s*.305,.281],[.095,.155,.012],{pitch:-.38,b:.004});
    k.box('rubber',[.394,s*.305,.232],[.010,.150,.062],{pitch:-.12,b:.002});k.box('rubber',[-.404,s*.305,.238],[.010,.150,.062],{pitch:.12,b:.002});
    for(let i=0;i<9;i++)k.box(i%2?'black':'amber',[-.272+i*.0655,s*.3835,.297],[.0655,.006,.017],{b:0});
    k.box('steel',[-.01,s*.226,.245],[.58,.012,.022],{b:.003});
    for(const x of [-.2,0,.2])k.box('steel',[x,s*.262,.262],[.028,.075,.018],{b:.003});
  }
  // 前脸：灯组、护杠、牵引钩、格栅
  for(const s of [-1,1]){
    k.box('black',[.372,s*.158,.312],[.052,.108,.064],{pitch:.34,b:.008});
    for(const o of [-.026,.026]){const c=[.392,s*.158+o,.314];k.lathe('steel',c,[1,0,.05],[[.022,-.006],[.0235,.012],[.0195,.014,'lamp'],[.0175,.007,'lamp'],[0,.009]],18)}
    k.box('signal',[.383,s*.217,.292],[.016,.008,.032],{b:.002});
    k.box('siren',[-.394,s*.175,.335],[.008,.056,.020],{b:.003});k.box('lamp',[-.394,s*.125,.335],[.008,.026,.020],{b:.003});
    k.pipe('steel',[[.35,s*.205,.225],[.42,s*.205,.232],[.424,s*.19,.262],[.424,s*.05,.266]],.0075,8);
    k.lathe('amber',[.405,s*.10,.185],[0,1,0],[[.014,-.006],[.02,-.006],[.02,.006],[.014,.006],[.014,-.006]],14);
  }
  k.pipe('steel',[[.424,-.05,.266],[.424,.05,.266]],.0075,8);
  for(let i=0;i<5;i++)k.box('charcoal',[.384-i*.0085,0,.292+i*.0105],[.012,.17,.0035],{pitch:.6,b:0});
  // 尾部散热格栅与排气
  k.box('black',[-.292,0,.399],[.112,.300,.010],{b:.003});for(let i=0;i<9;i++)k.box('steel',[-.338+i*.0115,0,.406],[.0035,.284,.011],{pitch:.5,b:0});
  k.box('black',[-.392,0,.30],[.014,.19,.055],{b:.004});for(let i=0;i<4;i++)k.box('steel',[-.4,0,.282+i*.012],[.004,.176,.004],{b:0});
  // 编号与十字标
  const w=(x,y,l,d)=>k.box('white',[x,y,.4135],[l,d,.003],{b:0});
  if(number===1){w(-.055,-.105,.10,.020);w(-.018,-.09,.022,.022)}else{for(const i of [0,1,2])w(-.10+i*.044,-.105,.013,.062);w(-.034,-.129,.044,.013);w(-.078,-.081,.044,.013)}
  // 激光雷达，扫描平面 0.47 m
  k.lathe('charcoal',[0,0,.408],[0,0,1],[[0,0],[.088,0],[.088,.010],[.074,.020],[.071,.032,'glass'],[.069,.034,'glass'],[.069,.088,'zinc'],[.074,.090,'zinc'],[.074,.108,'zinc'],[.066,.118,'zinc'],[.024,.120,A],[.022,.124,A],[0,.124]],32);
  for(let i=0;i<6;i++){const q=i/6*6.2832+.3;k.lathe('steel',[Math.cos(q)*.081,Math.sin(q)*.081,.417],[0,0,1],[[.005,0],[.005,.004],[0,.005]],6)}
  // 云台相机，双目镜头高 0.74 m
  k.lathe('steel',[.185,0,.392],[0,0,1],[[0,0],[.045,0],[.045,.012],[.030,.022],[.021,.03],[.021,.20],[.028,.205],[.034,.215,'charcoal'],[.036,.262,'charcoal'],[.030,.27],[0,.27]],20);
  k.pipe('black',[[.150,.03,.40],[.146,.026,.47],[.158,.020,.56],[.176,.026,.64],[.19,.03,.69]],.0055,7);
  k.box('charcoal',[.205,0,.738],[.120,.236,.094],{b:.014});k.box(A,[.198,0,.789],[.138,.244,.016],{b:.006});k.box(A,[.262,0,.781],[.040,.236,.010],{pitch:.3,b:.003});
  k.box('black',[.266,0,.738],[.010,.212,.074],{b:.004});
  for(const s of [-1,1]){
    k.lathe('steel',[.268,s*.066,.740],[1,0,0],[[.036,0],[.0365,.020],[.031,.024],[.029,.016,'glass'],[.013,.021,'window'],[.009,.022,'glass'],[0,.022]],26);
    k.lathe('charcoal',[.205,s*.118,.738],[0,s,0],[[.034,0],[.034,.012],[.022,.018,'amber'],[.01,.019,'amber'],[0,.02]],20);
  }
  k.lathe('amber',[.268,0,.752],[1,0,0],[[.0155,0],[.0155,.010],[.011,.011,'black'],[0,.007]],16);
  for(const o of [-.02,0,.02])k.lathe('lamp',[.270,o,.718],[1,0,0],[[.006,0],[.006,.004],[0,.005]],8);
  // 扬声器：语音询问用
  k.lathe('zinc',[.150,.0,.738],[-1,0,0],[[.014,-.005],[.016,.016],[.038,.042],[.041,.044],[.036,.040,'black'],[0,.018]],20);
  // 右后：两只氧气瓶；左后：急救箱
  for(const o of [0,.062]){const y=-.268-o;k.lathe('zinc',[-.335,y,.336],[1,0,0],[[0,0],[.018,.002],[.028,.014],[.029,.16],[.029,.162,'signal'],[.029,.178,'signal'],[.029,.18],[.024,.20],[.010,.212],[.010,.226,'amber'],[.013,.228,'amber'],[.013,.240,'amber'],[0,.242]],18)}
  for(const x of [-.285,-.195])k.box('black',[x,-.300,.331],[.016,.140,.070],{b:.004});
  k.box('white',[-.24,.303,.356],[.180,.128,.100],{b:.010});k.box('zinc',[-.24,.303,.362],[.184,.132,.007],{b:.002});
  k.cross('siren',[-.24,.303,.4075],.066,.022,.004);
  k.box('siren',[-.24,.3685,.356],[.052,.004,.018],{b:0});k.box('siren',[-.24,.3685,.356],[.018,.004,.052],{b:0});
  k.pipe('steel',[[-.275,.303,.402],[-.275,.303,.416],[-.205,.303,.416],[-.205,.303,.402]].map(p=>[p[0],p[1]-.045,p[2]]),.004,6);
  // 扶手、天线、警示灯
  for(const s of [-1,1])k.pipe('zinc',[[-.02,s*.19,.394],[-.02,s*.19,.425],[.10,s*.19,.425],[.10,s*.19,.394]],.005,7);
  for(const [x,y,h] of [[-.355,.185,.40],[-.355,-.185,.30]]){k.lathe('black',[x,y,.394],[0,0,1],[[.012,0],[.012,.02],[.007,.034],[.003,.05],[.0022,h],[0,h]],8);k.lathe('white',[x,y,.394+h],[0,0,1],[[.0045,-.01],[.0045,.008],[0,.012]],8)}
  k.lathe('charcoal',[-.195,.135,.394],[0,0,1],[[.026,0],[.026,.018],[.022,.022,'siren'],[.022,.046,'siren'],[.014,.058,'siren'],[0,.061]],18);
  return k.t;
}
// 推板机构。base 固定在车体两侧，tip 随液压杆伸出。
export function arm(){
  const b=new Kit(),t=new Kit();
  for(const s of [-1,1]){
    b.box('amber',[-.10,s*.418,.27],[.11,.050,.105],{b:.012});b.lathe('steel',[-.10,s*.392,.27],[0,s,0],[[.024,0],[.024,.056],[.014,.062],[0,.062]],16);
    b.lathe('charcoal',[-.06,s*.430,.27],[1,0,0],[[0,0],[.024,0],[.026,.012],[.026,.33],[.029,.332,'steel'],[.029,.356,'steel'],[.018,.36],[0,.36]],18);
    b.pipe('black',[[-.03,s*.43,.298],[.04,s*.43,.318],[.16,s*.43,.316],[.24,s*.43,.298]],.0055,7);
    b.box('steel',[.17,s*.405,.268],[.05,.04,.03],{b:.004});
    t.lathe('zinc',[.06,s*.43,.27],[1,0,0],[[0,0],[.0135,0],[.0135,.475],[0,.475]],14);
    t.box('steel',[.535,s*.43,.262],[.036,.05,.07],{b:.008});t.lathe('amber',[.532,s*.40,.27],[0,s,0],[[.014,0],[.014,.06],[0,.062]],12);
  }
  // 弧面推板
  const face=[],back=[];for(let i=0;i<=7;i++){const a=i/7,z=.105+a*.255,x=.612-.046*Math.sin(a*Math.PI*.92)+.004*a;face.push([x,z]);back.push([x-.016,z])}
  const poly=[...face,...back.reverse()];
  const n=14,W=.98;for(let i=0;i<n;i++){const y0=-W/2+W*i/n;const m=i%2?'black':'amber';
    for(let j=0;j<7;j++){const f=(q,o)=>[face[q][0],y0+W/n*o+(q-3.5)*.011,face[q][1]],c=p=>[p[0],Math.max(-W/2,Math.min(W/2,p[1])),p[2]];t.quad(m,c(f(j,0)),c(f(j,1)),c(f(j+1,1)),c(f(j+1,0)))}}
  t.hull('charcoal',poly.map(p=>[p[0]-.0012,p[1]]),-W/2,W/2,.003);
  t.box('zinc',[.606,0,.1],[.018,W,.030],{b:.004});t.box('charcoal',[.592,0,.362],[.038,W,.016],{b:.005});
  for(const y of [-.46,-.23,0,.23,.46])t.hull('charcoal',[[.575,.12],[.556,.18],[.549,.25],[.572,.345],[.545,.335],[.520,.24],[.540,.14]],y-.008,y+.008,.002);
  t.pipe('steel',[[.55,-.43,.25],[.55,.43,.25]],.014,10);
  for(const s of [-1,1])t.box('siren',[.592,s*.465,.378],[.018,.03,.012],{b:.003});
  return {base:b.t,tip:t.t};
}
export function uav(){
  const k=new Kit();
  // 机身：下壳、流线上壳、舱盖
  k.hull('charcoal',[[-.235,-.045],[.17,-.052],[.262,-.022],[.27,.012],[-.262,.018]],-.105,.105,.016);
  k.hull('signal',[[-.27,.008],[.274,.004],[.285,.018],[.215,.062],[.075,.088],[-.15,.090],[-.262,.052]],-.112,.112,.026);
  k.hull('white',[[-.262,.010],[.268,.006],[.268,.018],[-.262,.022]],-.118,.118,.003);
  k.hull('glass',[[.150,.0745],[.219,.0615],[.268,.036],[.255,.0335],[.150,.066]],-.055,.055,.004);
  k.box('black',[-.245,0,.030],[.060,.130,.050],{b:.008});for(let i=0;i<4;i++)k.box('lamp',[-.277,-.036+i*.024,.036],[.004,.014,.007],{b:0});
  k.cross('white',[-.035,0,.0915],.118,.040,.007);
  k.lathe('zinc',[-.175,0,.086],[0,0,1],[[.008,0],[.008,.032],[.034,.034,'white'],[.036,.040,'white'],[.030,.050,'white'],[0,.053]],22);
  for(const s of [-1,1]){k.pipe('black',[[-.215,s*.07,.07],[-.25,s*.085,.125],[-.262,s*.09,.17]],.0035,6);for(let i=0;i<5;i++)k.box('black',[-.10+i*.02,s*.1115,.045],[.007,.004,.026],{pitch:.35,b:0})}
  // 机臂、电机、护圈
  for(const i of [-1,1])for(const j of [-1,1]){
    const x=i*.45,y=j*.45,a=[i*.115,j*.075,.022],b=[x,y,.034];
    k.rod('black',a,b,.021,.0165,14);const d=norm(sub(b,a));k.rod('signal',add(a,d,.035),add(a,d,.085),.0265,.0265,14);k.rod('zinc',add(a,d,.088),add(a,d,.093),.0255,.0255,14);
    k.pipe('black',[add(add(a,d,.10),[0,0,.021]),add(add(a,d,.27),[0,0,.026]),add(add(a,d,.40),[0,0,.02])],.0035,6);
    k.lathe('charcoal',[x,y,.004],[0,0,1],[[0,0],[.030,0],[.036,.012],[.037,.040],[.041,.044,'steel'],[.041,.048,'steel'],[.043,.052,'zinc'],[.043,.086,'zinc'],[.038,.098,i>0?'signal':'white'],[.022,.106,i>0?'signal':'white'],[.007,.108],[.007,.150],[0,.150]],22);
    k.lathe(i>0?'lamp':'siren',[x,y,.004],[0,0,-1],[[.018,0],[.018,.008],[.010,.016],[0,.017]],14);
    const ring=Array.from({length:40},(_,q)=>[x+.292*Math.cos(q/40*6.28319),y+.292*Math.sin(q/40*6.28319),.108]);k.pipe('charcoal',ring,.0085,7,true);
    const lo=ring.map(p=>[p[0],p[1],.072]);k.pipe('charcoal',lo,.0055,6,true);
    for(let q=0;q<8;q++){const p=ring[q*5];k.rod('charcoal',[p[0],p[1],.07],[p[0],p[1],.11],.0045,.0045,6)}
    const outer=Math.atan2(j,i);const arc=Array.from({length:9},(_,q)=>{const g=outer-.62+q*.155;return [x+.294*Math.cos(g),y+.294*Math.sin(g),.108]});k.pipe(i>0?'signal':'white',arc,.0105,8);
    for(const q of [.9,-.9,3.1416]){const g=outer+q;k.rod('charcoal',[x+.034*Math.cos(g),y+.034*Math.sin(g),.034],[x+.291*Math.cos(g),y+.291*Math.sin(g),.075],.0065,.005,7)}
  }
  // 起落架
  for(const s of [-1,1]){
    for(const x of [-.12,.10])k.pipe('black',[[x,s*.082,-.040],[x*1.12,s*.135,-.090],[x*1.2,s*.172,-.148]],.0085,8);
    k.pipe('charcoal',[[-.235,s*.172,-.140],[-.205,s*.172,-.150],[.185,s*.172,-.150],[.225,s*.172,-.138]],.0095,9);
    for(const x of [-.17,.15])k.lathe('rubber',[x-.025,s*.172,-.150],[1,0,0],[[0,0],[.0135,0],[.0135,.05],[0,.05]],10);
    // 探照灯
    k.lathe('steel',[.215,s*.062,-.040],[.62,0,-1],[[0,-.012],[.021,-.010],[.023,.018],[.019,.020,'lamp'],[.017,.013,'lamp'],[0,.015]],16);
  }
  // 三轴云台相机，朝下
  k.lathe('steel',[.075,0,-.048],[0,0,-1],[[.034,0],[.034,.010],[.018,.016],[.018,.026],[0,.026]],18);
  for(const s of [-1,1])k.box('charcoal',[.075,s*.043,-.092],[.026,.010,.066],{b:.004});k.box('charcoal',[.075,0,-.066],[.026,.092,.010],{b:.003});
  const ball=[];for(let i=0;i<=9;i++){const a=i/9*2.45;ball.push([.037*Math.sin(a),-.037*Math.cos(a),'white'])}
  k.lathe('white',[.075,0,-.104],[0,0,-1],[...ball,[.026,.030,'black'],[.022,.034,'black'],[.019,.029,'glass'],[0,.033]],22);
  // 喊话扬声器
  k.lathe('zinc',[-.10,0,-.046],[0,0,-1],[[.014,0],[.016,.010],[.036,.030],[.038,.032],[.033,.028,'black'],[0,.012]],18);
  return k.t;
}
// 两叶桨，原点在桨毂，z 朝上，带扭转
export function prop(){
  const k=new Kit(),n=9;
  k.lathe('steel',[0,0,-.006],[0,0,1],[[0,0],[.017,0],[.017,.012],[.010,.018],[0,.02]],14);
  for(const s of [1,-1]){
    const S=Array.from({length:n+1},(_,i)=>{const t=i/n,r=.012+t*.262,c=.017+.030*Math.sin(Math.min(1,t*1.55+.12)*Math.PI*.62)*(t>.86?1-(t-.86)*3.6:1),a=.42*(1-t*.72),y0=c*.62,y1=-c*.38;
      const P=(y,z)=>[s*r,s*(y*Math.cos(a)+z*Math.sin(a)),z*Math.cos(a)-y*Math.sin(a)*-1*.55];return [P(y0,0),P(.002,.0045),P(y1,0),P(.002,-.0015)]});
    for(let i=0;i<n;i++){const m=i>=n-2?'signal':'black';for(let j=0;j<4;j++)k.quad(m,S[i][j],S[i+1][j],S[i+1][(j+1)%4],S[i][(j+1)%4])}
    k.quad('signal',...S[n]);
  }
  return k.t;
}
const move=(l,o)=>l.map(t=>({...t,p:t.p.map(p=>add(p,o))}));
const turn=(l,a)=>{const c=Math.cos(a),s=Math.sin(a),f=p=>[p[0]*c-p[1]*s,p[0]*s+p[1]*c,p[2]];return l.map(t=>({...t,p:t.p.map(f),...(t.n?{n:t.n.map(f)}:{})}))};
// 整机，供产品图使用
export function whole(id){
  if(id==='uav'){const o=uav();[[1,1,.5],[1,-1,-.9],[-1,1,-.7],[-1,-1,.8]].forEach(([i,j,a])=>o.push(...move(turn(prop(),a),[i*.45,j*.45,.15])));return o}
  const a=arm();return [...ugv(id==='g1'?'race':'hazard',id==='g1'?1:2),...run(0),...a.base,...a.tip];
}
