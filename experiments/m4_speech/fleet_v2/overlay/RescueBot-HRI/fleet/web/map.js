"use strict";
// 态势地图。世界坐标单位为米，+y 朝北，栅格从西北角开始。
// 设计约定「照亮废墟」：未探索区保持黑暗，空中初扫呈冷色微光，地面激光确认后完全点亮。
// 光照范围只由后端融合栅格决定，正射影像从不单独显示。
const TEAM = {uav:'#ee7420',g1:'#1ba890',g2:'#5a8ff0',hand:'#9aa7b0'};
const BRIGHT = {uav:'#ff9a4d',g1:'#45d6bd',g2:'#8db4ff'};
const CODES = {uav:'UAV-01',g1:'UGV-01',g2:'UGV-02',hand:'手势识别'};
const NAMES = {uav:'无人机',g1:'一号车',g2:'二号车',all:'全部设备'};
const KINDS = {victim:'被困人员',signal:'求救信号',hazard:'危险物品',fire:'火灾区域',block:'坍塌障碍'};
const ZONE_NAMES = {A:'办公楼',B:'危化仓库',C:'露天废墟',D:'设备通道'};
// 与后端一致的物理常数，仅用于按真实尺寸作图。
const CAMERA = {uav:1.38,ground:1.35};     // park._camera 水平视场角
const CLOSE_RANGE = 3.4;                   // mission.detect 近距复核距离
const RISK = {fire:[1.8,4.3],hazard:[1,4.3]}; // survey.add 禁行半径与高代价半径
const NAMEFONT = '"Microsoft YaHei UI","Microsoft YaHei","Noto Sans SC",sans-serif';
const NUMFONT = 'Bahnschrift,"DIN Alternate","Segoe UI",'+NAMEFONT;
const fmtPoint=(x,y)=>Number.isFinite(x)&&Number.isFinite(y)?'('+x.toFixed(1)+', '+y.toFixed(1)+') m':'位置未知';
const bound=(v,min,max)=>Math.max(min,Math.min(max,v));
const inside=({x,y})=>x>=-25&&x<25&&y<=20&&y>-20;
const isRisk=t=>['fire','hazard','block'].includes(t.kind);
const calm=()=>matchMedia('(prefers-reduced-motion:reduce)').matches;
const surface=(w,h)=>{const c=document.createElement('canvas');c.width=w;c.height=h;return c};
const ease=t=>1-(1-t)**3;

/* 三维沙盘。WebGL2 直接绘制，无第三方库。
   几何与地面贴图来自仿真网格（见 site.svg 的 metadata），能看到多少完全由后端融合栅格决定：
   未探索处不绘制，空中初扫只有冷色轮廓，地面激光确认后才显出材质与光照。 */
const SUN=(v=>{const l=Math.hypot(...v);return v.map(x=>x/l)})([-.4,-.55,.8]);
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)/255);
const mul=(a,b)=>{const o=new Float32Array(16);for(let c=0;c<4;c++)for(let r=0;r<4;r++)o[c*4+r]=a[r]*b[c*4]+a[4+r]*b[c*4+1]+a[8+r]*b[c*4+2]+a[12+r]*b[c*4+3];return o};
class View{
  constructor(cam,W,H,midX,midY){
    const cy=Math.cos(cam.yaw),sy=Math.sin(cam.yaw),cp=Math.cos(cam.pitch),sp=Math.sin(cam.pitch);
    this.f=[sy*cp,cy*cp,-sp];this.r=[cy,-sy,0];this.u=[sy*sp,cy*sp,cp];
    this.eye=[cam.x-this.f[0]*cam.dist,cam.y-this.f[1]*cam.dist,-this.f[2]*cam.dist];
    this.F=H/2/Math.tan(.27);this.midX=midX;this.midY=midY;this.dist=cam.dist;
    const n=Math.max(.6,cam.dist*.06),f=cam.dist+150,{r,u,eye,F}=this,ox=2*midX/W-1,oy=1-2*midY/H,ff=this.f;
    const row=(v,k)=>[v[0]*k,v[1]*k,v[2]*k,-(v[0]*eye[0]+v[1]*eye[1]+v[2]*eye[2])*k];
    const z=row(ff,1),x=row(r,2*F/W).map((v,i)=>v+z[i]*ox),y=row(u,2*F/H).map((v,i)=>v+z[i]*oy),a=(f+n)/(f-n);
    this.m=new Float32Array(16);
    for(let i=0;i<4;i++){this.m[i*4]=x[i];this.m[i*4+1]=y[i];this.m[i*4+2]=z[i]*a-(i===3?2*f*n/(f-n):0);this.m[i*4+3]=z[i]}
  }
  depth(x,y,z=0){return (x-this.eye[0])*this.f[0]+(y-this.eye[1])*this.f[1]+(z-this.eye[2])*this.f[2]}
  project(x,y,z=0){
    const a=x-this.eye[0],b=y-this.eye[1],c=z-this.eye[2],d=a*this.f[0]+b*this.f[1]+c*this.f[2];
    if(d<.3)return [-9999,-9999];
    const k=this.F/d;return [this.midX+(a*this.r[0]+b*this.r[1])*k,this.midY-(a*this.u[0]+b*this.u[1]+c*this.u[2])*k];
  }
  locate(u,v){
    const a=(u-this.midX)/this.F,b=(this.midY-v)/this.F,d=[0,1,2].map(i=>this.f[i]+this.r[i]*a+this.u[i]*b),t=-this.eye[2]/Math.min(d[2],-.03);
    return {x:this.eye[0]+d[0]*t,y:this.eye[1]+d[1]*t};
  }
}
const GLSL='#version 300 es\nprecision highp float;precision highp int;\n';
const CEILING='uniform highp sampler2D uHeight;float ceilingAt(vec2 p){float m=texture(uHeight,vec2((p.x+25.)/50.,(20.-p.y)/40.)).r*255.;return m>126.5?100.:m*.1+.12;}';
const SEEN='uniform sampler2D uMask;vec4 seen(vec2 p){vec2 q=vec2((p.x+25.)/50.,(20.-p.y)/40.),d=vec2(.0028,.0035);return (texture(uMask,q+d)+texture(uMask,q-d)+texture(uMask,q+vec2(d.x,-d.y))+texture(uMask,q+vec2(-d.x,d.y)))*.25;}'+
  'float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}'+
  'float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}';
const FIRE='uniform vec4 uFire[8];vec3 glow(vec3 p,vec3 n){vec3 s=vec3(0);for(int i=0;i<8;i++){if(uFire[i].w<=0.)continue;vec3 d=uFire[i].xyz-p;float q=dot(d,d);s+=uFire[i].w*(.3+.7*max(0.,dot(n,d/sqrt(q+.01))))/(1.+q*.22);}return s*vec3(1.,.4,.11);}';
const WAVE='uniform vec4 uWave[6];uniform vec3 uWaveC[6];vec3 sweep(vec3 p){vec3 s=vec3(0);for(int i=0;i<6;i++){if(uWave[i].w<=0.)continue;float d=length(p.xy-uWave[i].xy)-uWave[i].z;float w=.05+.018*uWave[i].z;s+=uWaveC[i]*uWave[i].w*(exp(-d*d/(w*w))+.3*smoothstep(-2.6,0.,d)*step(d,0.));}return s;}';
const SHADE='uniform highp sampler2DShadow uShadow;uniform mat4 uSun;'+
  'float sunlight(vec3 p,vec3 n){vec4 s=uSun*vec4(p+n*.05,1.);vec3 q=s.xyz*.5+.5;q.z-=.0012;float o=0.;for(int i=0;i<4;i++)o+=texture(uShadow,vec3(q.xy+(vec2(i&1,i>>1)-.5)*.00075,q.z));return o*.25;}'+
  'vec3 grade(vec3 c){c=c*(2.51*c+.03)/(c*(2.43*c+.59)+.14);return pow(clamp(c,0.,1.),vec3(1./2.2));}';
const PROGRAMS={
  solid:[`in vec3 p;in vec2 a;in vec3 n;uniform mat4 uView,uModel;uniform vec4 uPal[64];uniform float uQ;
    out vec3 wp,wn;out float ao;flat out vec4 mat;
    void main(){vec4 w=uModel*vec4(p/uQ,1.);wp=w.xyz;wn=mat3(uModel)*n;ao=a.y/255.;mat=uPal[int(a.x+.5)];gl_Position=uView*w;}`,
   CEILING+SEEN+FIRE+WAVE+SHADE+`uniform float uKind,uTime;uniform vec3 uEye,uTint;in vec3 wp,wn;in float ao;flat in vec4 mat;out vec4 o;
    void main(){
      vec3 n=normalize(wn),e=normalize(uEye-wp);if(dot(n,e)<0.)n=-n;
      vec3 c=pow(mat.rgb,vec3(2.2));int m=int(mat.a*4.+.5);
      float near=1.,scan=0.;vec2 heat=vec2(0);
      if(uKind<.5){
        if(wp.z>ceilingAt(wp.xy))discard;
        vec4 s=seen(wp.xy);vec2 k=n.xy*.45;s=max(s,seen(wp.xy+k)*vec4(1,1,0,0));
        float g=noise(wp.xy*2.3+wp.z*1.7)*.24-.12;float seenAt=max(s.r,s.g);seenAt+=g*.6*step(.09,seenAt);near=smoothstep(.36,.66,s.g+g);heat=s.ba;
        // 探测波到达后分三步成形：棱线大轮廓、点云细轮廓、实体与颜色
        float top=smoothstep(.6,.97,seenAt)*8.8-.05;
        if(wp.z>top){
          if(wp.z>smoothstep(.28,.52,seenAt)*8.8-.05)discard;
          vec2 q=abs(n.z)>.7?wp.xy:vec2(abs(n.x)>abs(n.y)?wp.y:wp.x,wp.z);
          float px=max(length(dFdx(q)),length(dFdy(q))),gap=max(.24,px*3.4);
          if(length(fract(q/gap)-.5)*gap>max(.036,px*.75))discard;
          vec3 cloud=mix(vec3(.16,.62,.95),vec3(.72,.95,1.),clamp(wp.z/7.,0.,1.));
          o=vec4(mix(cloud,vec3(1.,.76,.45),near*.7)*(.75+.5*heat.y)+sweep(wp)*.6,1.);return;
        }
        scan=max(heat.x,heat.y)*(1.-smoothstep(0.,.28,top-wp.z))*step(top,8.4)*step(.12,wp.z);
        float l=dot(c,vec3(.21,.72,.07));c=mix(vec3(l),c,.82);
      }
      float d=max(0.,dot(n,normalize(vec3(-.4,-.55,.8)))),sh=d>0.?sunlight(wp,n):0.;
      float up=n.z*.5+.5,oc=mix(.22,1.,ao*ao);
      vec3 amb=mix(vec3(.115,.105,.1),vec3(.31,.37,.46),up)*oc;
      vec3 lit=c*(amb*1.15+vec3(2.05,1.86,1.58)*d*sh);
      if(m==3||m==2){vec3 h=normalize(e+normalize(vec3(-.4,-.55,.8)));lit+=vec3(1.,.95,.86)*pow(max(0.,dot(n,h)),m==2?60.:26.)*sh*(m==2?.55:.28);lit+=vec3(.12,.15,.19)*pow(1.-max(0.,dot(n,e)),3.)*oc;}
      if(m==1)lit+=c*.9;
      if(uKind>.5)lit+=c*.16+uTint*pow(1.-max(0.,dot(n,e)),2.5)*.5;
      // 只有空中初扫的部分：冷色、低反差，没有材质
      float l=dot(c,vec3(.21,.72,.07));
      vec3 cold=vec3(.034,.052,.071)*(.55+l*1.3)*(.4+.75*d+.45*up)*oc;
      vec3 col=mix(mix(cold,lit*vec3(.62,.72,.86),.3),lit,near);
      col+=sweep(wp)*(.25+.75*oc)*step(uKind,.5)*(.35+l*1.6);
      col+=vec3(1.,.62,.3)*heat.x*.22*near+vec3(.3,.55,1.)*heat.y*.12;
      col+=glow(wp,n)*(c*1.5+.035)*oc;
      col+=mix(vec3(.45,.8,1.4),vec3(1.7,1.05,.5),near)*scan*1.6;
      o=vec4(grade(col),1.);
    }`],
  depth:['in vec3 p;uniform mat4 uSun;uniform float uQ;void main(){gl_Position=uSun*vec4(p/uQ,1.);}','out vec4 o;void main(){o=vec4(1);}'],
  ground:[`in vec3 q;uniform mat4 uView;out vec2 w;out float h;void main(){w=q.xy;h=q.z;gl_Position=uView*vec4(q,1.);}`,
   SEEN+FIRE+WAVE+`uniform sampler2D uGround;in vec2 w;in float h;out vec4 o;
    float rule(vec2 p,float s,float k){vec2 g=abs(fract(p/s-.5)-.5)*s/fwidth(p);return 1.-smoothstep(k-.5,k+.5,min(g.x,g.y));}
    void main(){
      vec2 uv=vec2((w.x+25.)/50.,(20.-w.y)/40.);float far=length(w/vec2(25.,20.));
      vec2 ed=abs(w)-vec2(25.,20.);float out_=max(ed.x,ed.y);
      vec3 voidc=vec3(.043,.055,.067);
      if(h<-1.59){
        // 台面以下：承重圈与方位刻度，随沙盘一起转
        float r=length(w),an=degrees(atan(w.x,w.y)),fr=fwidth(r);
        vec3 c=voidc*(.45+.55*smoothstep(-1.,9.,out_));
        float ring=smoothstep(fr,0.,abs(r-39.2)-2.)*.9;c=mix(c,vec3(.088,.108,.126),ring);
        c+=vec3(.2,.24,.27)*(1.-smoothstep(0.,1.6,min(abs(r-37.2),abs(r-41.2))/fr));
        float a5=abs(fract(an/5.-.5)-.5)*5.*r*.01745,a30=abs(fract(an/30.-.5)-.5)*30.*r*.01745;
        c+=vec3(.3,.35,.39)*(1.-smoothstep(.5,1.5,a5/fr))*step(37.2,r)*step(r,38.)+vec3(.62,.66,.68)*(1.-smoothstep(1.,2.,a30/fr))*step(37.2,r)*step(r,38.6);
        o=vec4(mix(c,voidc,smoothstep(41.2,58.,r)),1.);return;
      }
      if(h<-.001){
        // 台体侧面
        vec2 s=abs(w.x)>26.1?vec2(w.y,1.):vec2(w.x,.72);float k=-h/1.6,ticks=(1.-smoothstep(.5,1.5,abs(fract(s.x/5.-.5)-.5)*5./fwidth(s.x)))*step(k,.3);
        vec3 c=mix(vec3(.155,.182,.205),vec3(.062,.076,.09),k)*s.y;c+=vec3(.24)*(1.-smoothstep(0.,.05,k))+vec3(.2)*ticks;o=vec4(c,1.);return;
      }
      if(out_>0.){
        vec3 c=vec3(.13,.153,.172);c=mix(c,vec3(.36,.41,.45),1.-smoothstep(0.,1.6,out_/fwidth(w.x)));
        c+=vec3(.16)*rule(w,5.,.6)*step(.35,out_)*step(out_,.8);o=vec4(c,1.);return;
      }
      vec4 s=seen(w);float g=noise(w*2.3)*.24-.12;
      float A=max(s.r,s.g);A+=g*.6*step(.09,A);float line=smoothstep(.05,.2,A),air=smoothstep(.55,.86,A),near=smoothstep(.38,.64,s.g+g);
      vec2 c=abs(fract(w/5.-.5)-.5)*5.,fw=fwidth(w);
      float cross_=max(step(c.x,.42)*(1.-smoothstep(.4,1.4,c.y/fw.y)),step(c.y,.42)*(1.-smoothstep(.4,1.4,c.x/fw.x)));
      float hatch=smoothstep(.0,1.,1.-abs(fract((w.x+w.y)/.9)-.5)*.9/fw.x/.7);
      vec3 dark=vec3(.055,.071,.086)+vec3(.016)*clamp(hatch,0.,1.)+vec3(.1,.125,.145)*cross_;
      vec3 t=texture(uGround,uv).rgb;t=pow(t,vec3(2.2));
      float l=dot(t,vec3(.21,.72,.07));
      vec3 lit=pow(clamp(t*vec3(2.1,1.98,1.78)+.008,0.,1.),vec3(1./2.2));
      vec3 cold=pow(vec3(.030,.045,.060)*(.5+l*3.),vec3(1./2.2));
      vec3 col=mix(mix(cold,lit*vec3(.62,.72,.86),.3),lit,near);
      col+=rule(w,5.,.5)*.035;
      // 地面同样先出现测绘网格，再出点云，最后落成实景
      float px=max(fwidth(w.x),fwidth(w.y)),gap=max(.4,px*4.);vec2 dq=fract(w/gap)-.5;
      vec3 trace=vec3(.12,.42,.66)*rule(w,1.,.5)*.55+vec3(.3,.75,1.)*(1.-smoothstep(.8,1.5,length(dq)*gap/px))*smoothstep(.3,.5,A)*.7;
      col=mix(dark+trace*line,col,air);
      // 已知与未知的分界线
      float k=A,rim=1.-smoothstep(0.,1.8,abs(k-.1)/max(fwidth(k),.002));
      col+=vec3(.42,.47,.5)*rim*.55*step(.02,k)*step(k,.98);
      col+=vec3(1.,.66,.34)*s.b*.3*near+vec3(.35,.6,1.)*s.a*.18*line;
      col+=glow(vec3(w,.05),vec3(0,0,1))*(l*1.6+.06)*air+sweep(vec3(w,0.))*(.16+l*.9*air);
      o=vec4(col,1.);
    }`],
  edge:['in vec3 p;uniform mat4 uView;uniform float uQ;out vec3 wp;void main(){wp=p/uQ;gl_Position=uView*vec4(wp,1.);gl_Position.z-=.0006*gl_Position.w;}',
   CEILING+SEEN+WAVE+'in vec3 wp;out vec4 o;void main(){if(wp.z>ceilingAt(wp.xy))discard;vec4 s=seen(wp.xy);float A=max(s.r,s.g),n=smoothstep(.38,.64,s.g),fresh=1.-smoothstep(.8,1.,A);if(A<.05||wp.z>smoothstep(.04,.3,A)*9.)discard;vec3 c=mix(mix(vec3(.5,.64,.78),vec3(1.,.95,.86),n),vec3(.5,.9,1.),fresh);o=vec4(c+sweep(wp),mix(mix(.3,.12,n),.95,fresh));}'],
  flat:['in vec3 p;in vec4 c;in vec2 k;uniform mat4 uView;out vec4 vc;out vec2 vk;out vec3 wp;void main(){vc=c;vk=k;wp=p;gl_Position=uView*vec4(p,1.);}',
   'uniform float uAlpha,uTime;in vec4 vc;in vec2 vk;in vec3 wp;out vec4 o;void main(){float a=vc.a;int t=int(vk.y+.5);if(t==1)a*=smoothstep(0.,.08,.6-fract(vk.x-uTime));if(t==2)a*=.35+.65*smoothstep(.0,.12,abs(fract((wp.x+wp.y)/.8)-.5)-.22);if(t==3)a*=1.-vk.x*vk.x;if(t==4)a*=vk.x*vk.x;if(a<.004)discard;o=vec4(vc.rgb*a,a)*uAlpha;}'],
  puff:['in vec3 p;in vec4 c;in vec2 k;uniform mat4 uView;out vec4 vc;out vec2 vk;void main(){vc=c;vk=k;gl_Position=uView*vec4(p,1.);}',
   SEEN.replace('uniform sampler2D uMask;','uniform sampler2D uMask;uniform float uBeat;')+`in vec4 vc;in vec2 vk;out vec4 o;
    void main(){
      float y=vk.y*.5+.5;
      if(vc.z<.5){
        float n=noise(vec2(vk.x*1.7+vc.x*9.,y*2.1-uBeat*1.9+vc.x*5.)),m=noise(vec2(vk.x*4.+vc.x*3.,y*5.-uBeat*3.6));
        float x=vk.x+(n-.5)*1.1*y+(m-.5)*.35*y,w=.7*pow(max(0.,1.-y),.62)*smoothstep(-.05,.2,y)+.001;
        float f=(1.-abs(x)/w)*(1.12-y*.75)+(m-.5)*.5;f=smoothstep(0.,.75,f)*vc.w;if(f<.01)discard;
        vec3 q=mix(vec3(.75,.07,.01),vec3(1.,.36,.05),smoothstep(.05,.45,f));q=mix(q,vec3(1.,.8,.36),smoothstep(.5,.95,f*(1.15-y*.55)));
        o=vec4(q*f,f*.45);
      }else{
        vec2 q=vk*1.25+vc.x*17.;float n=noise(q+uBeat*.12)*.55+noise(q*2.3-uBeat*.2)*.3+noise(q*5.1)*.15;
        float a=smoothstep(1.,.15,length(vk)+(.5-n)*.95)*vc.w;if(a<.004)discard;
        vec3 q2=mix(vec3(.62,.25,.09),vec3(.17,.178,.19),smoothstep(0.,.3,vc.y))*(.55+n*.95);
        o=vec4(q2*a,a);
      }
    }`],
  shadow:['in vec3 p;uniform mat4 uView,uModel;uniform float uQ;void main(){vec4 w=uModel*vec4(p/uQ,1.);w.xy-=vec2(-.5,-.6875)*w.z;w.z=.03;gl_Position=uView*w;}','out vec4 o;uniform float uAlpha;void main(){o=vec4(0.,0.,0.,uAlpha);}'],
  ghost:['in vec3 p;uniform mat4 uView,uModel;uniform float uQ;void main(){gl_Position=uView*uModel*vec4(p/uQ,1.);}','out vec4 o;uniform vec3 uTint;uniform float uAlpha;void main(){o=vec4(uTint*uAlpha,uAlpha);}']
};
class Stage{
  constructor(canvas){
    this.el=canvas;this.ok=false;this.heat=0;this.anim=new Map();this.out=new Float32Array(9*6000);this.n=0;
    const g=this.g=canvas.getContext('webgl2',{antialias:true,alpha:false,stencil:true,powerPreference:'low-power',desynchronized:false});
    if(!g)throw Error('此浏览器不支持 WebGL2');
    const tag=g.getExtension('WEBGL_debug_renderer_info');
    this.renderer=String(g.getParameter(tag?tag.UNMASKED_RENDERER_WEBGL:g.RENDERER));
    this.soft=/swiftshader|llvmpipe|basic render|software/i.test(this.renderer);
  }
  async load(){
    const doc=await (await fetch('/site.svg',{cache:'force-cache'})).text(),m=doc.match(/<metadata id="scene">([\s\S]*?)<\/metadata>/);
    if(!m)throw Error('缺少三维数据');
    const info=this.info=JSON.parse(m[1]);
    const bin=Uint8Array.from(atob(info.data),c=>c.charCodeAt(0));info.data='';
    const raw=new Uint8Array(await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer());
    const img=new Image();img.src=info.ground;await img.decode();info.ground='';
    this.build(raw,img);this.ok=true;
  }
  build(raw,img){
    const g=this.g;this.P={};
    for(const [k,[vs,fs]] of Object.entries(PROGRAMS)){
      const p=g.createProgram();
      [[g.VERTEX_SHADER,vs],[g.FRAGMENT_SHADER,fs]].forEach(([t,s])=>{const o=g.createShader(t);g.shaderSource(o,GLSL+s);g.compileShader(o);if(!g.getShaderParameter(o,g.COMPILE_STATUS))throw Error(k+' '+g.getShaderInfoLog(o));g.attachShader(p,o)});
      ['p','a','n'].forEach((v,i)=>g.bindAttribLocation(p,i,v));if(k==='flat'||k==='puff'){g.bindAttribLocation(p,1,'c');g.bindAttribLocation(p,2,'k')}if(k==='ground')g.bindAttribLocation(p,0,'q');
      g.linkProgram(p);if(!g.getProgramParameter(p,g.LINK_STATUS))throw Error(k+' '+g.getProgramInfoLog(p));
      const u={};for(let i=0;i<g.getProgramParameter(p,g.ACTIVE_UNIFORMS);i++){const n=g.getActiveUniform(p,i).name.replace('[0]','');u[n]=g.getUniformLocation(p,n)}
      this.P[k]={p,u};
    }
    const vbo=data=>{const b=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,b);if(data)g.bufferData(g.ARRAY_BUFFER,data,g.STATIC_DRAW);return b};
    const vao=(b,list)=>{const v=g.createVertexArray();g.bindVertexArray(v);g.bindBuffer(g.ARRAY_BUFFER,b);for(const [i,n,t,z,s,o] of list){g.enableVertexAttribArray(i);g.vertexAttribPointer(i,n,t,z,s,o)}g.bindVertexArray(null);return v};
    const mesh=vbo(raw);
    this.mesh=vao(mesh,[[0,3,g.SHORT,false,12,0],[1,2,g.UNSIGNED_BYTE,false,12,6],[2,3,g.BYTE,true,12,8]]);
    this.lines=vao(mesh,[[0,3,g.SHORT,false,8,this.info.parts.edges[0]]]);
    const box=[],face=(a,b,c,d)=>box.push(...a,...b,...c,...c,...b,...d),X=26.2,Y=21.2,Z=-1.6;
    face([-90,-90,Z],[90,-90,Z],[-90,90,Z],[90,90,Z]);
    for(const s of [-1,1]){face([-X,s*Y,Z],[X,s*Y,Z],[-X,s*Y,0],[X,s*Y,0]);face([s*X,-Y,Z],[s*X,Y,Z],[s*X,-Y,0],[s*X,Y,0])}
    face([-X,-Y,0],[X,-Y,0],[-X,Y,0],[X,Y,0]);
    this.table=vao(vbo(new Float32Array(box)),[[0,3,g.FLOAT,false,12,0]]);
    this.wait=new Uint8Array(50000);this.live=new Uint32Array(50000);this.busyCell=new Uint8Array(50000);this.alive=0;this.flames=new Float32Array(32);this.waves=new Float32Array(24);this.waveC=new Float32Array(18);this.odo={};this.puffs=[];
    this.dyn=vbo();this.dynVao=vao(this.dyn,[[0,3,g.FLOAT,false,36,0],[1,4,g.FLOAT,false,36,12],[2,2,g.FLOAT,false,36,28]]);
    this.pal=new Float32Array(256);this.info.pal.slice(0,64).forEach((h,i)=>this.pal.set([...rgb('#'+h),+h[6]/4],i*4));
    const tex=(fn,filter=g.LINEAR,mip)=>{const t=g.createTexture();g.bindTexture(g.TEXTURE_2D,t);fn();for(const [k,v] of [[g.TEXTURE_MIN_FILTER,mip?g.LINEAR_MIPMAP_LINEAR:filter],[g.TEXTURE_MAG_FILTER,filter],[g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE],[g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE]])g.texParameteri(g.TEXTURE_2D,k,v);if(mip){g.generateMipmap(g.TEXTURE_2D);const x=g.getExtension('EXT_texture_filter_anisotropic');if(x)g.texParameterf(g.TEXTURE_2D,x.TEXTURE_MAX_ANISOTROPY_EXT,8)}return t};
    this.ground=tex(()=>g.texImage2D(g.TEXTURE_2D,0,g.RGB8,g.RGB,g.UNSIGNED_BYTE,img),g.LINEAR,true);
    this.mw=250;this.mh=200;this.pix=new Uint8Array(200000);this.goal=new Uint8Array(100000);
    this.elevation=tex(()=>g.texImage2D(g.TEXTURE_2D,0,g.R8,250,200,0,g.RED,g.UNSIGNED_BYTE,null),g.NEAREST);
    this.mask=tex(()=>g.texImage2D(g.TEXTURE_2D,0,g.RGBA8,250,200,0,g.RGBA,g.UNSIGNED_BYTE,this.pix));
    // 静态阴影只渲染一次
    const s=SUN,x=[s[1]/Math.hypot(s[0],s[1]),-s[0]/Math.hypot(s[0],s[1]),0],y=[s[1]*x[2]-s[2]*x[1],s[2]*x[0]-s[0]*x[2],s[0]*x[1]-s[1]*x[0]],k=1/33;
    this.sun=new Float32Array([x[0]*k,y[0]*k,-s[0]/40,0,x[1]*k,y[1]*k,-s[1]/40,0,x[2]*k,y[2]*k,-s[2]/40,0,0,0,0,1]);
    this.shade=tex(()=>g.texStorage2D(g.TEXTURE_2D,1,g.DEPTH_COMPONENT24,2048,2048));
    g.texParameteri(g.TEXTURE_2D,g.TEXTURE_COMPARE_MODE,g.COMPARE_REF_TO_TEXTURE);g.texParameteri(g.TEXTURE_2D,g.TEXTURE_COMPARE_FUNC,g.LEQUAL);
    const fb=g.createFramebuffer();g.bindFramebuffer(g.FRAMEBUFFER,fb);g.framebufferTexture2D(g.FRAMEBUFFER,g.DEPTH_ATTACHMENT,g.TEXTURE_2D,this.shade,0);
    g.viewport(0,0,2048,2048);g.enable(g.DEPTH_TEST);g.clear(g.DEPTH_BUFFER_BIT);g.enable(g.POLYGON_OFFSET_FILL);g.polygonOffset(2,3);
    this.use('depth');g.uniformMatrix4fv(this.u.uSun,false,this.sun);g.uniform1f(this.u.uQ,this.info.q);g.bindVertexArray(this.mesh);this.part('site');
    g.disable(g.POLYGON_OFFSET_FILL);g.bindFramebuffer(g.FRAMEBUFFER,null);
  }
  use(k){this.g.useProgram(this.P[k].p);return this.u=this.P[k].u}
  part(k){const [o,n]=this.info.parts[k];this.g.drawArrays(this.g.TRIANGLES,o/12,n)}
  /* 栅格变化时只改目标值，亮度逐帧趋近，新观测处带一次余晖。
     只有正在变化的格子进入 live 列表，画面稳定后这里不占时间。 */
  reveal(codes,layers,first,from){
    const {goal,pix,wait,live,busyCell}=this,pace=first==='sweep'?5:21;
    if(first){busyCell.fill(0);this.alive=0;wait.fill(0)}
    const sweep=first&&from?.length;if(sweep){pix.fill(0);goal.fill(0)}
    const instant=first&&!sweep;
    for(let i=0,j=0,k=0;i<50000;i++,j+=4,k+=2){
      const c=codes[i],near=layers.ground&&(c===2||c===3)?255:0,air=near||layers.aerial&&(c===1||c===4)?255:0;
      if(instant){goal[k]=pix[j]=air;goal[k+1]=pix[j+1]=near;pix[j+2]=pix[j+3]=0;continue}
      if(goal[k]===air&&goal[k+1]===near)continue;
      if(air>goal[k]||near>goal[k+1]){
        pix[j+(near>goal[k+1]?2:3)]=255;let d=0;
        if(from?.length){d=99;const x=i%250/5-25,y=20-(i/250|0)/5;for(const p of from)d=Math.min(d,Math.hypot(p.x-x,p.y-y))}
        wait[i]=Math.min(250,d*pace+i*7919%9);
      }
      goal[k]=air;goal[k+1]=near;
      if(!busyCell[i]){busyCell[i]=1;live[this.alive++]=i}
    }
    this.dirty=true;this.heat=1;this.stamp=0;
  }
  fade(now){
    if(!this.heat)return;
    const dt=this.stamp?Math.min(.12,(now-this.stamp)/1000):.016;this.stamp=now;
    const {goal,pix,wait,live,busyCell}=this,step=Math.ceil(dt*118),cool=Math.ceil(dt*190),tick=Math.ceil(dt*125);
    let n=0,lo=50000,hi=-1;
    for(let a=0;a<this.alive;a++){
      const i=live[a],j=i*4;
      if(wait[i]){wait[i]=wait[i]>tick?wait[i]-tick:0;live[n++]=i;continue}
      let grow=false;
      for(let q=0;q<2;q++){const v=pix[j+q],b=goal[i*2+q];if(v!==b){pix[j+q]=v<b?Math.min(b,v+step):Math.max(b,v-step);grow=true}}
      if(!grow){pix[j+2]=pix[j+2]>cool?pix[j+2]-cool:0;pix[j+3]=pix[j+3]>cool?pix[j+3]-cool:0}
      if(i<lo)lo=i;if(i>hi)hi=i;
      if(grow||pix[j+2]||pix[j+3])live[n++]=i;else busyCell[i]=0;
    }
    this.alive=n;
    const g=this.g,y0=this.dirty?0:lo/250|0,y1=this.dirty?199:hi/250|0;this.dirty=false;
    if(y1>=y0&&hi>=-1&&(hi>=0||y1===199)){g.activeTexture(g.TEXTURE0);g.bindTexture(g.TEXTURE_2D,this.mask);g.texSubImage2D(g.TEXTURE_2D,0,0,y0,250,y1-y0+1,g.RGBA,g.UNSIGNED_BYTE,pix,y0*1000)}
    this.heat=n?1:0;
  }
  /* 动态几何 */
  v(x,y,z,c,a,s=0,k=0){
    if((this.n+1)*9>this.out.length){const o=new Float32Array(this.out.length*2);o.set(this.out);this.out=o}
    const o=this.out,i=this.n++*9;o[i]=x;o[i+1]=y;o[i+2]=z;o[i+3]=c[0];o[i+4]=c[1];o[i+5]=c[2];o[i+6]=a;o[i+7]=s;o[i+8]=k;
  }
  tri(...p){for(const q of p)this.v(...q)}
  wpx(x,y,z=0){return Math.max(.004,this.view.depth(x,y,z)/this.view.F)}
  ribbon(pts,px,color,alpha=1,kind=0,z=.05,least=0){
    if(pts.length<2)return;
    const c=typeof color==='string'?rgb(color):color,n=pts.length,F=this.view.F;let s=0,lx=0,ly=0,rx=0,ry=0,lh=0,la=0,ls=0,d1x=0,d1y=0;
    for(let i=0;i<n;i++){
      const p=pts[i],b=pts[Math.min(n-1,i+1)];let ex=b[0]-p[0],ey=b[1]-p[1],l=Math.hypot(ex,ey);
      if(l){ex/=l;ey/=l}else{ex=d1x;ey=d1y}
      if(!i){d1x=ex;d1y=ey}
      let nx=-(d1y+ey),ny=d1x+ex;const m=Math.hypot(nx,ny)||1;nx/=m;ny/=m;
      const k=Math.min(2,1/Math.max(.3,ny*d1x-nx*d1y)),w=Math.max(least,Math.max(.004,this.view.depth(p[0],p[1])/F)*px)/2*k,h=p[2]??z,al=typeof alpha==='function'?alpha(i/(n-1)):alpha;
      const ax=p[0]+nx*w,ay=p[1]+ny*w,bx=p[0]-nx*w,by=p[1]-ny*w,q=s/1.05,u=kind===1;
      if(i){
        this.v(lx,ly,lh,c,la,u?ls:-1,kind);this.v(rx,ry,lh,c,la,u?ls:1,kind);this.v(ax,ay,h,c,al,u?q:-1,kind);
        this.v(ax,ay,h,c,al,u?q:-1,kind);this.v(rx,ry,lh,c,la,u?ls:1,kind);this.v(bx,by,h,c,al,u?q:1,kind);
      }
      lx=ax;ly=ay;rx=bx;ry=by;lh=h;la=al;ls=q;s+=l;d1x=ex;d1y=ey;
    }
  }
  ring(x,y,r,px,color,alpha=1,z=.06){const pts=[];const n=Math.max(28,Math.min(72,Math.round(r*18)));for(let i=0;i<=n;i++)pts.push([x+r*Math.cos(i/n*2*Math.PI),y+r*Math.sin(i/n*2*Math.PI)]);this.ribbon(pts,px,color,alpha,0,z)}
  disc(x,y,r,color,alpha,kind=0,from=0,to=2*Math.PI,z=.045,rim=alpha){
    const c=rgb(color),n=Math.max(8,Math.ceil((to-from)*8));
    for(let i=0;i<n;i++){const a=from+(to-from)*i/n,b=from+(to-from)*(i+1)/n;this.tri([x,y,z,c,alpha,0,kind],[x+r*Math.cos(a),y+r*Math.sin(a),z,c,rim,0,kind],[x+r*Math.cos(b),y+r*Math.sin(b),z,c,rim,0,kind])}
  }
  fence(x,y,r,h,color,alpha){
    const c=rgb(color),n=44;
    for(let i=0;i<n;i++){const a=i/n*2*Math.PI,b=(i+1)/n*2*Math.PI,p=[x+r*Math.cos(a),y+r*Math.sin(a)],q=[x+r*Math.cos(b),y+r*Math.sin(b)];
      this.tri([...p,0,c,alpha,1,4],[...q,0,c,alpha,1,4],[...p,h,c,alpha,0,4],[...p,h,c,alpha,0,4],[...q,0,c,alpha,1,4],[...q,h,c,alpha,0,4])}
  }
  // 竖直方向的细线，始终面向镜头
  post(a,b,px,color,alpha,to=alpha){
    const c=rgb(color),r=this.view.r,w=this.wpx(...a)*px/2,k=this.wpx(...b)*px/2;
    const p=[a[0]-r[0]*w,a[1]-r[1]*w,a[2]],q=[a[0]+r[0]*w,a[1]+r[1]*w,a[2]],s=[b[0]-r[0]*k,b[1]-r[1]*k,b[2]],t=[b[0]+r[0]*k,b[1]+r[1]*k,b[2]];
    this.tri([...p,c,alpha],[...q,c,alpha],[...s,c,to],[...s,c,to],[...q,c,alpha],[...t,c,to]);
  }
  model(x,y,z,yaw,k=1,p=0){const c=Math.cos(yaw)*k,s=Math.sin(yaw)*k,a=Math.cos(p),b=Math.sin(p);return new Float32Array([c*a,s*a,-b*k,0,-s,c,0,0,c*b,s*b,a*k,0,x,y,z,1])}
  ease(key,goal,now,rate){const o=this.anim.get(key)||{v:goal,at:now},d=goal-o.v,m=rate*Math.min(.12,(now-o.at)/1000);o.v=Math.abs(d)<=m?goal:o.v+Math.sign(d)*m;o.at=now;this.anim.set(key,o);if(o.v!==goal)this.busy=true;return o.v}
  size(W,H,dpr){const w=Math.round(W*dpr),h=Math.round(H*dpr);if(this.el.width!==w||this.el.height!==h){this.el.width=w;this.el.height=h}this.dpr=dpr;this.H=H}
  /* 火点：intensity 为 0 到 1。光照、火焰、烟都由同一组数据驱动。 */
  setHeight(encoded){
    if(this.lastHeight===encoded)return;
    const bytes=new Uint8Array(50000).fill(127);
    if(typeof encoded==='string'&&encoded.length===58336){
      const data=atob(encoded);
      if(data.length===43750)for(let i=0;i<bytes.length;i++){
        const bit=7*i,index=bit>>3;
        bytes[i]=((data.charCodeAt(index)<<8|data.charCodeAt(index+1))>>(9-(bit&7)))&127;
      }
    }
    const g=this.g;
    g.activeTexture(g.TEXTURE3);g.bindTexture(g.TEXTURE_2D,this.elevation);
    g.pixelStorei(g.UNPACK_ALIGNMENT,1);
    g.texSubImage2D(g.TEXTURE_2D,0,0,0,250,200,g.RED,g.UNSIGNED_BYTE,bytes);
    g.pixelStorei(g.UNPACK_ALIGNMENT,4);
    this.lastHeight=encoded;
  }
  setFires(list,beat){
    this.fires=list;this.flames.fill(0);
    list.slice(0,8).forEach((f,i)=>this.flames.set([f.x,f.y,f.z+f.s*.7,f.v*f.s*(.95+.2*Math.sin(beat*11+i*2)+.13*Math.sin(beat*23.7+i))*1.5],i*4));
  }
  // 探测波：[x, y, 半径, 强度]
  setWaves(list){this.waves.fill(0);list.slice(0,6).forEach((w,i)=>{this.waves.set([w.x,w.y,w.r,w.v],i*4);this.waveC.set(rgb(w.c),i*3)})}
  sweep(){const g=this.g;g.uniform4fv(this.u.uWave,this.waves);g.uniform3fv(this.u.uWaveC,this.waveC)}
  odometer(id,x,y){const o=this.odo[id]||(this.odo[id]={x,y,s:0}),d=Math.hypot(x-o.x,y-o.y);if(d<2)o.s+=d;o.x=x;o.y=y;return Math.floor(o.s/this.info.pitch*4)%4}
  smoke(beat){
    if(!this.fires?.length)return;
    const {r,u}=this.view,g=this.g,list=[],R=n=>{const v=Math.sin(n*127.1+3.3)*43758.5453;return v-Math.floor(v)};
    this.fires.forEach((f,j)=>{
      for(let i=0;i<13;i++){
        const life=((beat||3)*.085*(1+R(i+j*31)*.35)+i/13)%1,h=.5+life*(4.6+3*f.s),w=f.s*(.5+life*2.1);
        list.push({at:[f.x+life*life*3.2*f.s+(R(i*3+j)-.5)*.6*f.s,f.y-life*1.4*f.s+(R(i*5+j)-.5)*.6*f.s,f.z+h*f.s*.75],w,h:w,c:[R(i+j*7),life,1,f.v*.92*Math.min(1,life*7)*(1-life)**1.1]});
      }
      for(let i=0;i<7;i++){const a=R(i+j*13)*6.28,q=R(i*7+j)*f.s*.62,z=f.s*(.55+.55*R(i*11+j));list.push({at:[f.x+q*Math.cos(a),f.y+q*Math.sin(a),f.z+z*.86],w:z*.62,h:z,c:[R(i*17+j),0,0,f.v],near:-1})}
    });
    list.forEach(p=>p.d=this.view.depth(...p.at));list.sort((a,b)=>b.d-a.d);
    for(const {at:[x,y,z],w,h,c} of list){
      const q=(i,j)=>[x+r[0]*w*i+u[0]*h*j,y+r[1]*w*i+u[1]*h*j,z+r[2]*w*i+u[2]*h*j,c,c[3],i,j];
      this.tri(q(-1,-1),q(1,-1),q(-1,1),q(-1,1),q(1,-1),q(1,1));
    }
    this.use('puff');g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA);g.uniformMatrix4fv(this.u.uView,false,this.view.m);g.uniform1f(this.u.uBeat,beat||3);
    g.bindVertexArray(this.dynVao);g.bindBuffer(g.ARRAY_BUFFER,this.dyn);g.bufferData(g.ARRAY_BUFFER,this.out.subarray(0,this.n*9),g.DYNAMIC_DRAW);g.drawArrays(g.TRIANGLES,0,this.n);this.n=0;
  }
  /* 画一个视口。box 为左上角坐标系下的像素矩形。 */
  render(view,box,units,blocks,paint,o){
    const g=this.g,[x,y,w,h]=box.map(v=>Math.round(v*this.dpr)),Y=this.el.height-y-h;
    this.view=view;this.n=0;
    g.viewport(x,Y,w,h);g.scissor(x,Y,w,h);g.enable(g.SCISSOR_TEST);
    g.clearColor(.043,.055,.067,1);g.clearStencil(0);g.depthMask(true);g.clear(g.COLOR_BUFFER_BIT|g.DEPTH_BUFFER_BIT|g.STENCIL_BUFFER_BIT);
    g.enable(g.DEPTH_TEST);g.depthFunc(g.LEQUAL);g.disable(g.BLEND);
    const bind=(i,t,name)=>{g.activeTexture(g.TEXTURE0+i);g.bindTexture(g.TEXTURE_2D,t);if(this.u[name])g.uniform1i(this.u[name],i)};
    this.use('ground');g.uniformMatrix4fv(this.u.uView,false,view.m);bind(0,this.mask,'uMask');bind(1,this.ground,'uGround');g.uniform4fv(this.u.uFire,this.flames);this.sweep();
    g.bindVertexArray(this.table);g.enable(g.POLYGON_OFFSET_FILL);g.polygonOffset(1,2);g.drawArrays(g.TRIANGLES,0,36);g.disable(g.POLYGON_OFFSET_FILL);
    this.use('solid');g.uniformMatrix4fv(this.u.uView,false,view.m);g.uniformMatrix4fv(this.u.uSun,false,this.sun);g.uniform4fv(this.u.uPal,this.pal);g.uniform1f(this.u.uQ,this.info.q);g.uniform3fv(this.u.uEye,view.eye);g.uniform4fv(this.u.uFire,this.flames);this.sweep();
    bind(0,this.mask,'uMask');bind(2,this.shade,'uShadow');bind(3,this.elevation,'uHeight');
    g.uniformMatrix4fv(this.u.uModel,false,this.model(0,0,0,0));g.uniform1f(this.u.uKind,0);g.uniform3f(this.u.uTint,0,0,0);
    g.bindVertexArray(this.mesh);this.part('site');
    const solid=this.u;
    const each=(u,fn)=>{fn(this.model(u.x,u.y,u.z,u.yaw,u.k,u.tilt),u.id);if(u.id==='uav'){
      const m=this.model(u.x,u.y,u.z,u.yaw,u.k,u.tilt);for(const i of [-1,1])for(const j of [-1,1])fn(mul(m,this.model(i*.45,j*.45,.15,u.spin*i*j+i)),'prop');
    }else{fn(this.model(u.x,u.y,u.z,u.yaw,u.k),'run'+u.run);
      const c=Math.cos(u.yaw)*u.k,s=Math.sin(u.yaw)*u.k;fn(this.model(u.x,u.y,u.z,u.yaw,u.k),'arm_base');fn(this.model(u.x+c*u.reach,u.y+s*u.reach,u.z-.05*u.k*u.reach/.27,u.yaw,u.k),'arm_tip')}};
    g.uniform1f(this.u.uKind,1);
    for(const b of blocks){g.uniformMatrix4fv(solid.uModel,false,this.model(b.x,b.y,0,b.yaw));this.part('block')}
    // 初扫轮廓线
    g.enable(g.BLEND);g.blendFunc(g.SRC_ALPHA,g.ONE_MINUS_SRC_ALPHA);g.depthMask(false);
    this.use('edge');bind(3,this.elevation,'uHeight');g.uniformMatrix4fv(this.u.uView,false,view.m);g.uniform1f(this.u.uQ,this.info.q);bind(0,this.mask,'uMask');this.sweep();
    g.bindVertexArray(this.lines);g.drawArrays(g.LINES,0,this.info.parts.edges[1]);
    // 地面标绘，被遮住的部分减淡
    paint(this);
    const flush=()=>{
      if(!this.n)return;
      this.use('flat');g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA);g.uniformMatrix4fv(this.u.uView,false,view.m);g.uniform1f(this.u.uTime,o.beat*.9);
      g.bindVertexArray(this.dynVao);g.bindBuffer(g.ARRAY_BUFFER,this.dyn);g.bufferData(g.ARRAY_BUFFER,this.out.subarray(0,this.n*9),g.DYNAMIC_DRAW);
      g.uniform1f(this.u.uAlpha,1);g.drawArrays(g.TRIANGLES,0,this.n);
      g.depthFunc(g.GREATER);g.uniform1f(this.u.uAlpha,.2);g.drawArrays(g.TRIANGLES,0,this.n);g.depthFunc(g.LEQUAL);this.n=0;
    };
    flush();
    g.bindVertexArray(this.mesh);
    // 设备投影
    this.use('shadow');g.uniformMatrix4fv(this.u.uView,false,view.m);g.uniform1f(this.u.uQ,this.info.q);g.uniform1f(this.u.uAlpha,.5);
    g.blendFunc(g.SRC_ALPHA,g.ONE_MINUS_SRC_ALPHA);g.enable(g.STENCIL_TEST);g.stencilFunc(g.EQUAL,0,255);g.stencilOp(g.KEEP,g.KEEP,g.INCR);
    for(const b of blocks){g.uniformMatrix4fv(this.u.uModel,false,this.model(b.x,b.y,0,b.yaw));this.part('block')}
    for(const u of units)each(u,(m,k)=>{g.uniformMatrix4fv(this.u.uModel,false,m);this.part(k)});
    g.disable(g.STENCIL_TEST);g.disable(g.BLEND);g.depthMask(true);
    // 被建筑挡住时仍能看到轮廓
    g.enable(g.BLEND);g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA);g.depthMask(false);g.depthFunc(g.GREATER);
    g.clear(g.STENCIL_BUFFER_BIT);g.enable(g.STENCIL_TEST);
    this.use('ghost');g.uniformMatrix4fv(this.u.uView,false,view.m);g.uniform1f(this.u.uQ,this.info.q);
    for(const u of units){g.uniform3fv(this.u.uTint,rgb(u.on?TEAM[u.id]:'#66727c'));g.uniform1f(this.u.uAlpha,.5);each(u,(m,k)=>{g.uniformMatrix4fv(this.u.uModel,false,m);this.part(k)})}
    g.disable(g.STENCIL_TEST);g.depthFunc(g.LEQUAL);g.depthMask(true);g.disable(g.BLEND);
    this.use('solid');
    for(const u of units){g.uniform3fv(solid.uTint,u.on?rgb(BRIGHT[u.id]).map(v=>v*(u.active?1:.45)):[0,0,0]);each(u,(m,k)=>{g.uniformMatrix4fv(solid.uModel,false,m);this.part(k)})}
    g.enable(g.BLEND);g.depthMask(false);
    o.over?.(this);flush();
    this.smoke(o.beat);
    g.depthMask(true);g.disable(g.BLEND);g.disable(g.SCISSOR_TEST);
  }
}

class Atlas {
  constructor(canvas,handlers){
    this.el=canvas;
    this.ctx=canvas.getContext('2d',{alpha:true});
    this.handlers=handlers;
    this.site=new Image();
    this.reference=true;this.mode='photo';this.cam=[0,0,1,0,1.56];this.unit3=80;
    this.zoom=1;this.dx=this.dy=0;
    this.layers={aerial:true,ground:true,paths:true,tracks:true,view:true,targets:true,zones:true,scenic:true};
    this.hits=[];this.places=new Map();this.poses=new Map();this.fresh=[];this.pings=new Map();
    this.state={devices:[],targets:[]};
    this.live=false;this.version=0;this.budget=33;this.cost=0;
    this.split=null;this.lastGrid=null;this.drag=null;
    this.maskAir=surface(1,1);this.maskGround=surface(1,1);this.cells=surface(1,1);this.edges=surface(1,1);
    this.base=surface(1,1);this.scratch=surface(1,1);
    this.bind();
    this.resize=new ResizeObserver(()=>{this.key='';this.paint(performance.now())});
    this.resize.observe(canvas);
  }
  // 影像加载后预先调好明暗两版，避免逐帧滤镜。
  prepare(){
    const w=2500,h=2000;
    this.lit=surface(w,h);
    let c=this.lit.getContext('2d');c.filter='brightness(.8) contrast(1.06)';c.drawImage(this.site,0,0,w,h);
    this.dim=surface(w/2,h/2);
    c=this.dim.getContext('2d');c.filter='saturate(.2) brightness(.36) contrast(1.1)';c.drawImage(this.site,0,0,w/2,h/2);
    c.filter='none';c.globalCompositeOperation='color';c.fillStyle='#3f6f96';c.globalAlpha=.55;c.fillRect(0,0,w/2,h/2);
    this.key='';this.draw();
  }
  pushPoses(devices){
    if(!Array.isArray(devices)||devices.length!==3||!this.live||!this.state.ready||this.state.estop)return;
    const now=performance.now();
    const gap=bound(now-(this.pushed||now-100),60,170);
    for(const d of devices){
      if(!this.state.devices.some(q=>q.id===d.id)||![d.x,d.y,d.z,d.yaw].every(Number.isFinite))return;
      const from=this.pose(d.id,now)||d;
      this.poses.set(d.id,{from,to:d,at:now,span:gap});
    }
    this.pushed=now;this.pushUntil=now+480;
    this.draw();
  }
  setState(state,live=true){
    const now=performance.now(),gap=bound(now-(this.stamp||now),120,700);
    this.stamp=now;this.live=live;
    if(!live||state.estop||!state.ready)this.pushUntil=0;
    if(!(now<this.pushUntil))for(const d of state.devices){
      if(!Number.isFinite(d.x)||!Number.isFinite(d.y))continue;
      const old=this.pose(d.id,now),jump=!old||Math.hypot(old.x-d.x,old.y-d.y)>7;
      const to={x:d.x,y:d.y,z:Number(d.z)||0,yaw:Number(d.yaw)||0};
      // 只在两次真实回报之间补间，不做任何外推。
      const shift=!state.estop&&!jump&&Math.hypot(old.x-to.x,old.y-to.y)+Math.abs(old.z-to.z)+Math.abs(Math.sin((old.yaw-to.yaw)/2))>.006;
      this.poses.set(d.id,{from:shift?old:to,to,at:shift?now:-1e4,span:gap});
    }
    for(const t of state.targets){
      if(t.kind!=='block'||!Number.isFinite(t.x))continue;
      const old=this.pose(t.id,now),to={x:t.x,y:t.y,z:0,yaw:Number(t.yaw)||0},shift=!state.estop&&old&&Math.hypot(old.x-t.x,old.y-t.y)>.004;
      this.poses.set(t.id,{from:shift?old:to,to,at:shift?now:-1e4,span:gap});
    }
    this.state=state;
    this.updateGrid(now);
    this.draw();
  }
  pose(id,now){
    const p=this.poses.get(id);if(!p)return null;
    const k=bound((now-p.at)/p.span,0,1),a=p.from,b=p.to;
    let turn=(b.yaw-a.yaw)%(2*Math.PI);if(turn>Math.PI)turn-=2*Math.PI;if(turn<-Math.PI)turn+=2*Math.PI;
    return {x:a.x+(b.x-a.x)*k,y:a.y+(b.y-a.y)*k,z:a.z+(b.z-a.z)*k,yaw:a.yaw+turn*k};
  }
  updateGrid(now=performance.now()){
    const m=this.state.map;
    if(!m||!m.grid||this.lastGrid===m.grid)return;
    if(m.w>2000||m.h>2000||m.w<1||m.h<1)return;
    const raw=atob(m.grid),n=m.w*m.h;
    if(raw.length!==n)return;
    const resized=!this.codes||this.codes.length!==n,prev=resized?null:this.codes,codes=new Uint8Array(n);
    let ground=0,aerial=0,seen=0;
    for(let i=0;i<n;i++){
      const c=codes[i]=raw.charCodeAt(i);
      if(c===2||c===3)ground++;else if(c)aerial++;
    }
    this.split={ground:ground*100/n,aerial:aerial*100/n};
    if(prev&&this.live){
      // 本次回报里新增的观测单元，短暂发亮。空中为冷色，地面为暖色。
      const cv=surface(m.w,m.h),c=cv.getContext('2d'),img=c.createImageData(m.w,m.h);
      for(let i=0,j=0;i<n;i++,j+=4){
        const a=prev[i],b=codes[i],near=b===2||b===3,was=a===2||a===3;
        if((!a&&b)||(near&&!was)){
          img.data.set(near?[255,214,163,235]:[126,182,255,190],j);seen++;
        }
      }
      if(seen&&seen<n*.45){c.putImageData(img,0,0);if(this.mode!=='3d'){this.fresh.push({cv,at:now});if(this.fresh.length>5)this.fresh.shift()}}
    }
    this.codes=codes;this.size=[m.w,m.h];this.lastGrid=m.grid;
    this.masks(!prev?'sweep':!this.live);
  }
  masks(first=true){
    if(!this.codes)return;
    if(this.stage?.ok&&this.codes.length===50000)this.stage.reveal(this.codes,this.layers,first,first===true?null:first==='sweep'?[{x:0,y:-17}]:this.state.devices);
    const [w,h]=this.size,{aerial,ground}=this.layers;
    for(const k of ['maskAir','maskGround','cells','edges'])if(this[k].width!==w||this[k].height!==h)this[k]=surface(w,h);
    const make=(cv,fn)=>{const c=cv.getContext('2d'),img=c.createImageData(w,h);for(let i=0,j=0;i<this.codes.length;i++,j+=4){const v=fn(this.codes[i]);if(v)img.data.set(v,j)}c.putImageData(img,0,0)};
    const on=[0,0,0,255];
    make(this.maskAir,c=>(aerial&&(c===1||c===4))||(ground&&(c===2||c===3))?on:0);
    make(this.maskGround,c=>ground&&(c===2||c===3)?on:0);
    make(this.cells,c=>ground&&c===3?[255,232,200,255]:0);
    make(this.edges,c=>aerial&&c===4?[134,178,222,255]:0);
    this.version++;
  }
  /* 三维视角 */
  setMode(mode){
    if(mode==='3d'&&!this.stage?.ok)return false;
    const was=this.mode;this.mode=mode;this.reference=mode!=='grid';
    if(this.stage)this.stage.el.hidden=mode!=='3d';
    this.flight=null;this.home=null;this.key='';
    if(mode==='3d'&&was!=='3d'){this.cam=[0,0,1,0,1.56];this.fitAt='';this.arrive=true}
    this.paint(performance.now());this.draw();return true;
  }
  turn(dyaw,dpitch=0){
    this.moved=true;const c=this.flight?this.flight.to:this.cam;
    this.flyCam([c[0],c[1],c[2],c[3]+dyaw,bound(c[4]+dpitch,.36,1.56)],380);
  }
  northUp(){const c=this.cam;this.flyCam([c[0],c[1],c[2],0,c[4]],480)}
  flyCam(to,span=900){
    let d=(to[3]-this.cam[3])%(2*Math.PI);if(d>Math.PI)d-=2*Math.PI;if(d<-Math.PI)d+=2*Math.PI;
    to=[...to];to[3]=this.cam[3]+d;
    if(calm()){this.cam=to;this.flight=null}else this.flight={from:[...this.cam],to,at:performance.now(),span};
    this.draw();
  }
  /* 转台：以沙盘中心为轴，设备和镜头目标一起转 */
  rotate(a,from=this.cam){
    const c=Math.cos(a),s=Math.sin(a);
    this.cam=[from[0]*c-from[1]*s,from[0]*s+from[1]*c,this.cam[2],from[3]-a,this.cam[4]];
  }
  setOrbit(on){
    if(this.orbit===on)return;
    this.orbit=on;this.inertia=0;this.spunAt=0;this.handlers.orbit?.(on);
    if(on){this.follow=null;this.handlers.follow?.(null);this.moved=true;this.flyCam([0,0,Math.min(this.cam[2],.9),this.cam[3],bound(this.cam[4],.62,.9)],900)}
    this.draw();
  }
  // 环绕时让长边也留在画面里
  spinStep(now){
    const dt=this.spunAt?Math.min(.1,(now-this.spunAt)/1000):0;this.spunAt=now;
    if(this.flight||this.drag){return}
    if(this.orbit)this.rotate(-.14*dt);
    else if(this.inertia){this.rotate(this.inertia*dt);this.inertia*=Math.exp(-3.2*dt);if(Math.abs(this.inertia)<.015)this.inertia=0}
  }
  outside(p){return Math.abs(p.x)>26.2||Math.abs(p.y)>21.2}
  fires(){
    const list=this.layers.targets?this.state.targets.filter(t=>t.kind==='fire'&&!t.rejected&&!t.id.startsWith('F')).map(t=>({x:t.x-.3,y:t.y-.6,z:.1,s:1.25,v:1})):[];
    if(this.layers.scenic)for(const f of this.state.scene?.fires||[]){
      if(f.detected&&[f.x,f.y,f.z,f.size].every(Number.isFinite))list.push({x:f.x,y:f.y,z:f.z,s:f.size,v:1});
    }
    return list;
  }
  /* 探测波只从在线且正在作业的设备发出。无人机的波到相机视场边缘为止，地面车的波到近距相机量程为止。 */
  probes(units,beat){
    const list=[];if(!beat||!this.layers.view)return list;
    for(const {d,p} of units){
      if(!d.online)continue;
      if(d.id==='uav'){
        if(p.z<2)continue;
        const R=(p.z-.16)*Math.tan(CAMERA.uav/2)*1.25,T=1.5;
        for(const g of [0,1/3,2/3]){const k=(beat/T+g)%1;list.push({x:p.x,y:p.y,r:k*R,v:.85*Math.min(1,k*5)*(1-k)**.7,c:'#7fd6ff'})}
      }else if(d.speed>0){const k=(beat/2.2+(d.id==='g2'?.5:0))%1;list.push({x:p.x,y:p.y,r:k*CLOSE_RANGE,v:.5*Math.min(1,k*5)*(1-k),c:BRIGHT[d.id]})}
    }
    return list;
  }
  // 让整个园区正好放进可用画幅，返回初始机位。
  frameAll(W,H,midX,midY,top,bottom,side){
    const key=[W,H,midX].join();if(this.fitAt===key)return;this.fitAt=key;
    const yaw=.34,pitch=.86,pts=[];
    for(const x of [-25,25])for(const y of [-20,20])pts.push([x*1.05,y*1.06,-1.6]);pts.push([-13,17,6],[13,17,6]);
    let x=0,y=0,dist=80;
    for(let i=0;i<14;i++){
      const v=new View({x,y,yaw,pitch,dist},W,H,midX,midY),q=pts.map(p=>v.project(...p)),us=q.map(p=>p[0]),vs=q.map(p=>p[1]);
      const a=Math.min(...us),b=Math.max(...us),c=Math.min(...vs),d=Math.max(...vs);
      dist*=Math.max((b-a)/(W-side-52),(d-c)/(H-top-bottom));
      const m=v.locate((a+b)/2,(c+d)/2),n=v.locate(midX,(top+H-bottom)/2);x+=m.x-n.x;y+=m.y-n.y;
    }
    this.unit3=dist;this.start=[x,y,1,yaw,pitch];
    if(this.arrive){this.arrive=false;this.flyCam(this.start,1500)}
    else if(!this.moved&&!this.follow&&!this.home&&!this.flight)this.cam=[...this.start];
  }
  viewOf(cam,W,H,midX,midY,unit=this.unit3){return new View({x:cam[0],y:cam[1],yaw:cam[3],pitch:cam[4],dist:unit/cam[2]},W,H,midX,midY)}
  paint3d(now,W,H,dpr){
    const c=this.ctx,st=this.stage,top=W<560?44:48,bottom=58,side=W>760?74:12,midX=(side+W-40)/2,midY=(top+H-bottom)/2;
    this.midX=midX;this.midY=midY;this.frameAll(W,H,midX,midY,top,bottom,side);
    this.spinStep(now);
    if(this.flight){
      const f=this.flight,k=bound((now-f.at)/f.span,0,1),e=k<.5?4*k*k*k:1-(2-2*k)**3/2;
      this.cam=f.from.map((v,i)=>i===2?v*(f.to[2]/v)**e:v+(f.to[i]-v)*e);if(k>=1)this.flight=null;
    }else if(this.follow&&!this.drag){const p=this.pose(this.follow,now);if(p){
      const c=this.cam,k=calm()?1:1-Math.exp(-7*Math.min(.12,(now-(this.chaseAt||now))/1000)),lean=p.z/Math.tan(c[4]);this.chaseAt=now;
      // 飞行中的无人机按实际高度取景，让机体而不是投影点居中
      const goal=[p.x+Math.sin(c[3])*lean,p.y+Math.cos(c[3])*lean,this.chase||c[2]];let far=0;
      goal.forEach((g,i)=>{const d=g-c[i];c[i]=Math.abs(d)<.004?g:c[i]+d*k;far=Math.max(far,Math.abs(d))});
      if(c[2]===this.chase)this.chase=0;st.chasing=far>.004;
    }}else st.chasing=false;
    const m=this.cam;m[0]=bound(m[0],-25,25);m[1]=bound(m[1],-22,20);m[2]=bound(m[2],.8,14);m[4]=bound(m[4],.34,1.56);
    const view=this.view=this.viewOf(m,W,H,midX,midY);this.scale=view.F/view.dist;this.zoom=m[2];
    const beat=calm()||!this.live||this.state.estop?0:now/1000;
    st.size(W,H,Math.min(this.busy||this.cost>14?1:1.5,dpr));st.busy=false;st.fade(now);st.setHeight(this.state.map?.height||null);st.setFires(this.fires(),beat||3);
    const units=this.state.devices.map(d=>({d,p:this.pose(d.id,now)})).filter(q=>q.p);st.setWaves(this.probes(units,beat));
    const blocks=this.layers.targets?this.state.targets.filter(t=>t.kind==='block'&&!t.rejected).map(t=>({id:t.id,yaw:Number(t.yaw)||0,...(p=>({x:p?.x??t.x,y:p?.y??t.y}))(this.pose(t.id,now))})):[];
    const draw=(v,box,lens)=>{
      const models=units.map(({d,p})=>{
        const air=d.id==='uav',want=(lens?46:air?52:40)*v.depth(p.x,p.y,p.z)/v.F/(air?1.5:.86);
        const k=st.ease((lens?'l':'')+'k'+d.id,d.arm?1:bound(want,1,2.5),now,2);
        const travel=now<this.pushUntil?this.poses.get(d.id)?.to.arm_travel:d.arm_travel;
        return {id:d.id,x:p.x,y:p.y,z:air?p.z:0,yaw:p.yaw,k,reach:air?0:Number.isFinite(travel)?bound(travel,0,1)*.27:travel===null?0:st.ease((lens?'l':'')+'a'+d.id,['放下推板','推移'].includes(d.arm)?.27:0,now,.24),spin:air&&d.online&&p.z>.25?beat*31:.6,run:air?0:st.odometer(d.id,p.x,p.y),tilt:air?st.ease('tilt',d.online&&p.z>1?bound(this.velocity(d.id,now)*.045,0,.27):0,now,.5):0,on:d.online&&this.live,active:this.state.selected===d.id};
      });
      st.render(v,box,models,blocks,s=>this.decals(s,units,models,beat,now),{beat,over:s=>this.beams(s,units,models,beat)});
      return models;
    };
    const models=draw(view,[0,0,W,H]);
    c.setTransform(1,0,0,1,0,0);c.clearRect(0,0,this.el.width,this.el.height);c.setTransform(dpr,0,0,dpr,0,0);
    const f=this.f=bound(Math.round(W/78),12,15);
    this.names3d(W,H,f);
    this.overlay(W,H,f,units,models,beat,now);
    this.gesture(W,H,f,now);
    if(this.lens){
      const {box:[x,y,w,h]}=this.lens,v=this.viewOf(this.lens.cam,w,h,x+w/2,y+h/2);
      // 透镜使用独立机位，投影中心换算到自己的矩形内
      const own=this.viewOf(this.lens.cam,w,h,w/2,h/2),lm=draw(own,this.lens.box,true),keep=[this.view,this.hits,this.places];
      c.save();c.beginPath();c.rect(x,y,w,h);c.clip();c.clearRect(x,y,w,h);
      this.view=v;this.places=this.lens.places||=new Map();this.overlay(W,H,12,units,lm,beat,now,this.lens.box);
      c.restore();[this.view,this.hits,this.places]=keep;
    }
  }
  // 轨迹点按 0.3 m 抽稀，后端每次给新数组，按长度和末点缓存
  thin(d){
    const e=d.trail.at(-1),k=d.trail.length+'|'+e,c=(this.trails||={})[d.id];if(c?.k===k)return c.o;
    const o=[];let q=null;for(const p of d.trail)if(!q||Math.abs(p[0]-q[0])+Math.abs(p[1]-q[1])>.3)o.push(q=p);
    this.trails[d.id]={k,o};return o;
  }
  velocity(id,now){const p=this.poses.get(id);return !p||now-p.at>p.span*1.6?0:Math.hypot(p.to.x-p.from.x,p.to.y-p.from.y)/p.span*1000}
  names3d(W,H,f){
    for(const [name,x,y] of [['北',0,39.6],['东',39.6,0],['南',0,-39.6],['西',-39.6,0]]){const [u,v]=this.project(x,y,-1.6);if(u>4&&u<W-46&&v>50&&v<H-8)this.text(name,u,v,name==='北'?'#ff7a6b':'#93a1ab',f,'center',NAMEFONT,700)}
    if(!this.layers.zones)return;
    for(const [z,x,y] of [['A',-24.4,19.2],['B',24.4,19.2],['C',-24.4,-19.2],['D',24.4,-19.2]]){
      let [u,v]=this.project(x,y);const name=ZONE_NAMES[z],h=f+10,w=f*(name.length+1)+20;
      const left=u<W/2;u=left?u+4:u-w-4;v-=h/2;
      if(u>-w&&u<W*.15&&v<H*.42)u=Math.max(u,(this.gutter||0)+8);
      if(v+h>H-60&&u+w>W*.2&&u<W*.8)v=H-62-h;
      if(u<4||v<46||u+w>W-46||v+h>H-4)continue;
      this.ctx.fillStyle='#0b0e11c4';this.ctx.fillRect(u,v,w,h);
      this.text(z,u+8,v+h/2+.5,'#f1eee6',f+1,'left',NUMFONT,600);this.text(name,u+f+12,v+h/2+.5,'#b3bec5',f,'left');
    }
    const [u,v]=this.project(0,-20.7);if(v<H-6)this.text('基地',u,v+4,'#c9d1d6',12,'center');
  }
  decals(s,units,models,beat,now){
    if(this.layers.zones){
      s.ribbon([[0,-20],[0,20]],1.3,'#ffffff',.2,1);s.ribbon([[-25,0],[25,0]],1.3,'#ffffff',.2,1);
      if(this.zoneHint){
        const i='BD'.includes(this.zoneHint)?0:-25,j='CD'.includes(this.zoneHint)?-20:0,w=[1,.97,.9];
        s.tri([i,j,.03,w,.1],[i+25,j,.03,w,.1],[i,j+20,.03,w,.1],[i,j+20,.03,w,.1],[i+25,j,.03,w,.1],[i+25,j+20,.03,w,.1]);
        s.ribbon([[i+.2,j+.2],[i+24.8,j+.2],[i+24.8,j+19.8],[i+.2,j+19.8],[i+.2,j+.2]],2,'#f1eee6',.7);
      }
    }
    const show=id=>id===this.highlightId||id===this.state.focus||id===this.viewing;
    if(this.layers.targets)for(const t of this.state.targets){
      if(t.rejected||!Number.isFinite(t.x))continue;
      const color=this.tone(t),r=RISK[t.kind],at=this.pose(t.id,now)||t;
      if(r){s.disc(t.x,t.y,r[1],color,.13,2);s.ring(t.x,t.y,r[1],1.6,color,.75);s.disc(t.x,t.y,r[0],color,.2);s.ring(t.x,t.y,r[0],2,color,.95)}
      else if(t.kind==='block'){
        const y=Number(t.yaw)||0,q=(a,b)=>[at.x+a*Math.cos(y)-b*Math.sin(y),at.y+a*Math.sin(y)+b*Math.cos(y)],o=[q(-1.6,-.72),q(1.6,-.72),q(1.6,.72),q(-1.6,.72),q(-1.6,-.72)];
        s.ribbon(o,2,color,.9);
      }else if(t.kind==='signal'){
        s.disc(t.x,t.y,.95,'#f1eee6',.16);s.ring(t.x,t.y,.95,1.8,'#f1eee6',.9);
        if(beat)for(const g of [0,.5]){const k=(beat*.45+g)%1;s.ring(t.x,t.y,.95+k*2.4,2,'#f1eee6',.7*(1-k))}
      }else{s.disc(t.x,t.y,.62,color,.34);s.ring(t.x,t.y,.62,2,color,1)}
      if(show(t.id)){const k=calm()?1:ease(bound((now-(this.lockAt||0))/420,0,1)),R=(r?r[1]:1.25)+(1-k)*3;for(let i=0;i<4;i++){const a=this.cam[3]*-1+i*Math.PI/2+.25,p=[];for(let j=0;j<=8;j++)p.push([t.x+R*Math.cos(a+j*.135),t.y+R*Math.sin(a+j*.135)]);s.ribbon(p,3,'#f1eee6',k)}}
    }
    for(const {d,p} of units){
      const active=this.state.selected===d.id,u=models.find(q=>q.id===d.id),color=TEAM[d.id];
      if(this.layers.tracks&&d.trail?.length>1)s.ribbon([...this.thin(d),[p.x,p.y]],active?3.2:2.2,color,k=>(.12+.8*k)*(active?1:.75),0,.05,.05);
      if(this.layers.paths&&d.path?.length&&d.online){
        const path=[[p.x,p.y],...d.path];
        s.ribbon(path,active?6:5,'#0b0e11',.62,0,.055);s.ribbon(path,active?3:2.3,BRIGHT[d.id],1,1,.06);
        const e=d.path.at(-1);s.ring(...e,.42,2.2,BRIGHT[d.id],1);s.disc(...e,.15,BRIGHT[d.id],1);
      }
      if(this.layers.view&&d.online&&this.live){
        if(d.id==='uav'){
          const q=this.shot(p);
          if(q){const w=rgb('#ffb27a');s.tri([...q[0],.04,w,.1],[...q[1],.04,w,.1],[...q[2],.04,w,.1],[...q[0],.04,w,.1],[...q[2],.04,w,.1],[...q[3],.04,w,.1]);s.ribbon([...q,q[0]],1.8,'#ffb27a',.85)}
        }else s.disc(p.x,p.y,CLOSE_RANGE,color,.55,0,p.yaw-CAMERA.ground/2,p.yaw+CAMERA.ground/2,.05,.03);
      }
      const R=(d.id==='uav'?.55:.72)*u.k,b=u.on?BRIGHT[d.id]:'#7b8791';
      s.disc(p.x,p.y,R,'#0b0e11',.45);s.ring(p.x,p.y,R,active?3:1.8,b,active?1:.75);
      if(active){const a=p.yaw,k=R+.42*u.k*.6,h=.2*u.k,n=rgb(b);s.tri([p.x+k*1.25*Math.cos(a),p.y+k*1.25*Math.sin(a),.07,n,1],[p.x+R*1.14*Math.cos(a+.3),p.y+R*1.14*Math.sin(a+.3),.07,n,1],[p.x+R*1.14*Math.cos(a-.3),p.y+R*1.14*Math.sin(a-.3),.07,n,1])}
    }
    for(const [id,at] of this.pings){
      const k=(now-at)/2600,t=this.state.targets.find(t=>t.id===id);
      if(k>=1||!t){this.pings.delete(id);continue}
      for(const lag of [0,.16,.32]){const q=(k-lag)/.6;if(q>0&&q<1)s.ring(t.x,t.y,.7+ease(q)*6,3,'#fff0dc',.9*(1-q))}
    }
  }
  // 机载相机按真实高度与视场角投到地面的四角
  shot(p){
    if(p.z<2)return null;
    const a=(p.z-.16)*Math.tan(CAMERA.uav/2),b=a*.75,c=Math.cos(p.yaw),s=Math.sin(p.yaw);
    return [[b,a],[b,-a],[-b,-a],[-b,a]].map(([i,j])=>[p.x+i*c-j*s,p.y+i*s+j*c]);
  }
  beams(s,units,models,beat){
    if(this.layers.targets)for(const t of this.state.targets){const r=RISK[t.kind];if(r&&!t.rejected){s.fence(t.x,t.y,r[1],.8,this.tone(t),.34);s.fence(t.x,t.y,r[0],1.7,this.tone(t),.5)}}
    for(const {d,p} of units){
      if(d.id!=='uav'||p.z<.8)continue;
      const u=models.find(q=>q.id==='uav'),e=[p.x,p.y,p.z];
      s.post([p.x,p.y,.05],e,1.6,BRIGHT.uav,.9,.3);
      const q=d.online&&this.live&&this.layers.view&&this.shot(p);
      if(q){const w=rgb('#ffb27a');for(let i=0;i<4;i++){const a=q[i],b=q[(i+1)%4];s.post([...a,.05],e,1.2,'#ffb27a',.5,.12);s.tri([...a,.05,w,.05],[...b,.05,w,.05],[...e,w,.015])}}
      // 相机扫描光幕，沿真实视场来回扫
      if(q&&beat&&d.speed>0){
        const w=(beat*.55)%2,t=w<1?w:2-w,mix_=(a,b)=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t],a=mix_(q[0],q[3]),b=mix_(q[1],q[2]),c=rgb('#ffd2a8');
        s.tri([...a,.06,c,.3],[...b,.06,c,.3],[...e,c,.02]);s.ribbon([a,b],2.6,c,.95,0,.07);
      }
      // 旋翼转动时的扫掠面与前后航灯
      const co=Math.cos(p.yaw),si=Math.sin(p.yaw),ct=Math.cos(u.tilt),st=Math.sin(u.tilt),K=u.k,put=(x,y,z)=>[p.x+((x*ct+z*st)*co-y*si)*K,p.y+((x*ct+z*st)*si+y*co)*K,p.z+(z*ct-x*st)*K];
      if(u.on&&p.z>.25)for(const i of [-1,1])for(const j of [-1,1]){
        const m=put(i*.45,j*.45,.16),c=rgb('#dfe6ea'),ring=[];
        for(let h=0;h<=20;h++)ring.push(put(i*.45+.27*Math.cos(h*.31416),j*.45+.27*Math.sin(h*.31416),.16));
        for(let h=0;h<20;h++)s.tri([...m,c,.06],[...ring[h],c,.16],[...ring[h+1],c,.16]);
        const lamp=put(i*.49,j*.49,-.02),on=i>0?1:beat%1.2<.14?1:.35,z=s.wpx(...lamp)*(i>0?9:13),r=s.view.r,h=s.view.u,k=rgb(i>0?'#fff2cf':'#ff4436');
        for(let n=0;n<12;n++){const A=n*.5236,B=A+.5236,o=t=>[lamp[0]+(r[0]*Math.cos(t)+h[0]*Math.sin(t))*z,lamp[1]+(r[1]*Math.cos(t)+h[1]*Math.sin(t))*z,lamp[2]+(r[2]*Math.cos(t)+h[2]*Math.sin(t))*z];s.tri([...lamp,k,.85*on],[...o(A),k,0],[...o(B),k,0])}
      }
    }
  }
  overlay(W,H,f,units,models,beat,now,box){
    const marks=[];
    if(this.layers.targets)for(const t of this.state.targets){
      if(t.rejected||!Number.isFinite(t.x))continue;
      const p=this.pose(t.id,now)||t,[u,v]=this.project(p.x,p.y),up=isRisk(t)?22:26;
      marks.push({u,v:v-up,foot:v,kind:'target',data:t,label:t.id});
    }
    for(const {d,p} of units){
      const m=models.find(q=>q.id===d.id),[u,v]=this.project(p.x,p.y,m.z+.45*m.k);
      marks.push({u,v,kind:'device',data:d,pose:p,label:CODES[d.id]});
    }
    const [x,y,w,h]=box||[0,0,W,H];
    this.hits=marks.filter(p=>p.u>=x-8&&p.v>=y-8&&p.u<=x+w+8&&p.v<=y+h+8);
    for(const p of this.hits)if(p.kind==='device'&&p.data.state==='询问')this.voice(p,beat);
    for(const p of this.hits)if(p.kind==='target')this.line(p.u,p.v+8,p.u,p.foot,'#f1eee6b0',1.4);
    this.labels(W,H,f,box);
    for(const p of this.hits)if(p.kind==='target')this.marker(p,0,now);
    for(const p of this.hits)if(p.kind==='device'&&!p.data.online){const r=11;this.line(p.u-r,p.v-r,p.u+r,p.v+r,'#ff5a66',2.6);this.line(p.u-r,p.v+r,p.u+r,p.v-r,'#ff5a66',2.6)}
  }
  /* 拖拽指挥：框选、派车、推移障碍。松手后由界面给出确认面板。 */
  polygon(pts,fill,stroke,width=1.6,dash=[]){
    const c=this.ctx;c.beginPath();pts.forEach((p,i)=>{const q=this.project(...p);i?c.lineTo(...q):c.moveTo(...q)});c.closePath();
    if(fill){c.fillStyle=fill;c.fill()}c.setLineDash(dash);c.strokeStyle=stroke;c.lineWidth=width;c.stroke();c.setLineDash([]);
  }
  tag(label,u,v,W,H,tone='#f1eee6',ink='#11161a'){
    const c=this.ctx;c.font='600 13px '+NUMFONT;const w=c.measureText(label).width+16,x=bound(u-w/2,4,W-w-4),y=bound(v,46,H-26);
    c.beginPath();c.roundRect(x,y,w,23,3);c.fillStyle=tone;c.fill();this.text(label,x+8,y+12,ink,13,'left',NUMFONT,600);
  }
  // 推移只能沿障碍的长轴或短轴，与后端判定一致。
  shovePlan(t,p){
    const yaw=Number(t.yaw)||0;let best=null;
    for(let k=0;k<4;k++){const a=yaw+k*Math.PI/2,d=(p.x-t.x)*Math.cos(a)+(p.y-t.y)*Math.sin(a);if(!best||d>best.d)best={a,d}}
    const d=bound(best.d,0,4);return {ok:best.d>=.6,d,x:t.x+d*Math.cos(best.a),y:t.y+d*Math.sin(best.a),yaw,a:best.a};
  }
  gesture(W,H,f,now){
    const g=this.drag?.act?this.drag:this.pendingOrder,c=this.ctx;
    if(this.drag&&!this.drag.act&&this.drag.hold){
      const k=bound((now-this.drag.at-110)/210,0,1);
      if(k>0){this.circle(this.drag.u,this.drag.v,19,null,'#0b0e11a0',5);c.beginPath();c.arc(this.drag.u,this.drag.v,19,-Math.PI/2,-Math.PI/2+2*Math.PI*k);c.strokeStyle='#f1eee6';c.lineWidth=3;c.stroke()}
    }
    if(!g)return;
    if(g.act==='box'){
      const {x0,y0,x1,y1}=g.box,pts=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
      this.polygon(pts,'#f4741f24','#0b0e11b0',4.5);this.polygon(pts,null,'#ff9a4d',2);
      for(const p of pts){const [u,v]=this.project(...p);c.fillStyle='#ff9a4d';c.fillRect(u-3.5,v-3.5,7,7)}
      const q=pts.map(p=>this.project(...p)),v=Math.max(...q.map(p=>p[1]));
      if(this.drag)this.tag(Math.abs(x1-x0).toFixed(1)+' × '+Math.abs(y1-y0).toFixed(1)+' m',(Math.min(...q.map(p=>p[0]))+Math.max(...q.map(p=>p[0])))/2,v+8,W,H,'#ff9a4d','#1c0c02');
    }else if(g.act==='send'){
      const p=this.pose(g.id,now);if(!p)return;
      const t=g.to&&this.state.targets.find(t=>t.id===g.to),e=t||g.point,[a,b]=this.project(p.x,p.y),[u,v]=this.project(e.x,e.y),n=Math.hypot(u-a,v-b);
      if(n<6)return;
      const mx=(a+u)/2,my=(b+v)/2-Math.min(70,n*.22),tone=BRIGHT[g.id];
      for(const [color,w] of [['#0b0e11c0',7],[tone,3]]){c.beginPath();c.moveTo(a,b);c.quadraticCurveTo(mx,my,u,v);c.strokeStyle=color;c.lineWidth=w;c.stroke()}
      const ang=Math.atan2(v-my,u-mx);c.save();c.translate(u,v);c.rotate(ang);c.beginPath();c.moveTo(4,0);c.lineTo(-13,-8);c.lineTo(-9,0);c.lineTo(-13,8);c.closePath();c.fillStyle=tone;c.fill();c.strokeStyle='#0b0e11';c.lineWidth=1.5;c.stroke();c.restore();
      if(t){this.circle(u,v,17,null,tone,2.4)}
      if(this.drag)this.tag(NAMES[g.id]+' → '+(t?t.id:e.x.toFixed(1)+', '+e.y.toFixed(1)),u,v+18,W,H,tone,'#11161a');
    }else if(g.act==='shove'){
      const t=this.state.targets.find(t=>t.id===g.id);if(!t)return;
      const s=g.plan,co=Math.cos(s.yaw),si=Math.sin(s.yaw),pts=[[-1.4,-.5],[1.4,-.5],[1.4,.5],[-1.4,.5]].map(([i,j])=>[s.x+i*co-j*si,s.y+i*si+j*co]);
      this.polygon(pts,s.ok?'#f2b33d55':'#ffffff18',s.ok?'#ffd38a':'#9aa7b0',2,[6,4]);
      const [a,b]=this.project(t.x,t.y),[u,v]=this.project(s.x,s.y);
      if(s.ok){this.line(a,b,u,v,'#0b0e11c0',7);this.line(a,b,u,v,'#ffc35c',3);const ang=Math.atan2(v-b,u-a);c.save();c.translate(u,v);c.rotate(ang);c.beginPath();c.moveTo(6,0);c.lineTo(-10,-8);c.lineTo(-10,8);c.closePath();c.fillStyle='#ffc35c';c.fill();c.restore()}
      if(this.drag)this.tag(s.ok?t.id+' 推移 '+s.d.toFixed(1)+' m':'拖远一点',u,v+16,W,H,'#ffc35c','#1f1300');
    }
  }
  setTool(on){this.tool=on;this.el.classList.toggle('boxing',!!on);this.draw()}
  clearOrder(){this.pendingOrder=null;this.draw()}
  // 选区内的真实统计：已探索比例按栅格逐格计数。
  inspect(b){
    const [x0,x1]=[b.x0,b.x1].sort((p,q)=>p-q),[y0,y1]=[b.y0,b.y1].sort((p,q)=>p-q),inBox=t=>t.x>=x0&&t.x<=x1&&t.y>=y0&&t.y<=y1;let n=0,seen=0;
    if(this.codes){const [w]=this.size;for(let j=Math.max(0,Math.floor((20-y1)*5));j<Math.min(200,(20-y0)*5);j++)for(let i=Math.max(0,Math.floor((x0+25)*5));i<Math.min(250,(x1+25)*5);i++){n++;if(this.codes[j*w+i])seen++}}
    return {targets:this.state.targets.filter(t=>!t.rejected&&inBox(t)),devices:this.state.devices.filter(inBox),seen:n?seen*100/n:0};
  }
  setLayer(k,v){this.layers[k]=v;this.masks();this.draw()}
  fit(){this.follow=null;this.moved=false;this.handlers.follow?.(null);if(this.mode==='3d')this.flyCam(this.start);else this.fly(0,0,1)}
  // 查看目标时镜头移过去，离开后回到原来的视角。操作员自己动过地图就不再复位。
  visit(x,y,zoom){
    if(!this.home&&this.mode==='3d')this.home=this.flight?this.flight.to:[...this.cam];
    else if(!this.home){const v=this.flight?this.flight.to:[this.dx,this.dy,this.zoom],S=this.unit*v[2];this.home=[-v[0]/S,v[1]/S,v[2]]}
    this.moved=false;this.look(x,y,zoom);
  }
  leave(){
    const h=this.home;this.home=null;
    if(h&&!this.moved&&!this.follow){if(h.length===5){if(this.mode==='3d')this.flyCam(h)}else if(this.mode!=='3d')this.look(...h)}
  }
  // 视口平移与缩放动画，目标为世界坐标。
  look(x,y,zoom){
    if(this.mode==='3d'){this.flyCam([x,y,zoom*1.25,this.cam[3],Math.min(this.cam[4],.95)]);return}
    const S=this.unit*zoom;
    this.fly(-x*S,y*S,zoom);
  }
  fly(dx,dy,zoom){
    if(calm()){this.dx=dx;this.dy=dy;this.zoom=zoom;this.flight=null}
    else this.flight={from:[this.dx,this.dy,this.zoom],to:[dx,dy,zoom],at:performance.now()};
    this.draw();
  }
  setFollow(id){
    this.follow=id;this.flight=null;
    if(this.mode==='3d'){this.chase=id?Math.max(3.4,this.cam[2]):0;this.moved=true;this.draw();return}
    if(id){const p=this.pose(id,performance.now());if(p)this.look(p.x,p.y,Math.max(2.1,this.zoom))}
    this.draw();
  }
  ping(id){this.pings.set(id,performance.now());this.draw()}
  highlight(id){if(this.highlightId===id)return;this.highlightId=id;if(id)this.lockAt=performance.now();this.draw()}
  hintZone(z){if(this.zoneHint===z)return;this.zoneHint=z;this.draw()}
  project(x,y,z=0){return this.mode==='3d'?this.view.project(x,y,z):[this.cx+x*this.scale,this.cy-y*this.scale]}
  locate(u,v){return this.mode==='3d'?this.view.locate(u,v):{x:(u-this.cx)/this.scale,y:(this.cy-v)/this.scale}}
  magnify(factor,u=this.midX,v=this.midY){
    if(this.mode==='3d'){
      const c=this.cam;this.flight=null;this.moved=true;
      const a=this.view.locate(u,v);c[2]=bound(c[2]*factor,.8,14);this.view=this.viewOf(c,this.width,this.height,this.midX,this.midY);
      const b=this.view.locate(u,v);if(c[2]>.8){c[0]=bound(c[0]+a.x-b.x,-25,25);c[1]=bound(c[1]+a.y-b.y,-22,20)}
      this.draw();return;
    }
    this.flight=null;this.moved=true;
    const z=bound(this.zoom*factor,1,7),ratio=z/this.zoom;
    this.dx=(this.cx-u)*ratio+u-this.midX;
    this.dy=(this.cy-v)*ratio+v-this.midY;
    this.zoom=z;this.draw();
  }
  hitAt(u,v){
    if(this.mode==='3d'&&!this.view)return null;
    const label=this.hits.find(p=>p.rect&&u>p.rect.x&&u<p.rect.x+p.rect.w&&v>p.rect.y&&v<p.rect.y+p.rect.h);
    if(label)return label;
    let best=null,d=20;
    for(const pt of this.hits){const q=Math.hypot(pt.u-u,pt.v-v);if(q<d){d=q;best=pt}}
    if(best||this.mode!=='3d')return best;
    // 直接点中模型本体也算
    const g=this.view.locate(u,v),near=[];
    for(const pt of this.hits){
      if(pt.kind==='device'&&pt.data.id!=='uav')near.push([Math.hypot(pt.pose.x-g.x,pt.pose.y-g.y)-1.3,pt]);
      else if(pt.data.kind==='block'){const t=pt.data,a=Number(t.yaw)||0,x=g.x-t.x,y=g.y-t.y;near.push([Math.max(Math.abs(x*Math.cos(a)+y*Math.sin(a))-1.7,Math.abs(y*Math.cos(a)-x*Math.sin(a))-.9),pt])}
    }
    near.sort((a,b)=>a[0]-b[0]);
    return near[0]?.[0]<0?near[0][1]:null;
  }
  bind(){
    const el=this.el;
    const local=e=>{const box=el.getBoundingClientRect();return [e.clientX-box.left,e.clientY-box.top]};
    const clip=p=>({x:bound(p.x,-24.5,24.5),y:bound(p.y,-19.5,19.5)});
    const grab=(u,v)=>this.mode==='3d'?this.view.locate(u,v):null;
    el.addEventListener('wheel',e=>{
      e.preventDefault();
      this.magnify(e.deltaY<0?1.21:1/1.21,...local(e));this.hover(...local(e));
    },{passive:false});
    const begin=act=>{
      const d=this.drag;if(!d)return;
      clearTimeout(d.timer);d.act=act;d.hold=false;d.moved=true;el.classList.add('ordering');
      if(act==='box'){const p=clip(this.locate(d.u,d.v));d.box={x0:p.x,y0:p.y,x1:p.x,y1:p.y}}
    };
    const update=(u,v)=>{
      const d=this.drag,p=clip(this.locate(u,v));
      if(d.act==='box'){d.box.x1=p.x;d.box.y1=p.y}
      else if(d.act==='send'){const hit=this.hitAt(u,v);d.point=p;d.to=hit?.kind==='target'?hit.data.id:''}
      else if(d.act==='shove')d.plan=this.shovePlan(d.item,p);
      this.draw();
    };
    el.addEventListener('pointerdown',e=>{
      const [u,v]=local(e);
      if(e.button===2||e.button===1){
        if(this.mode!=='3d')return;
        el.setPointerCapture(e.pointerId);this.flight=null;
        this.setOrbit(false);this.inertia=0;
        this.drag={u,v,spin:[...this.cam],moved:false};this.spun=false;return;
      }
      if(e.button!==0)return;
      el.setPointerCapture(e.pointerId);
      this.flight=null;
      const hit=this.hitAt(u,v),placing=el.classList.contains('placing'),free=!placing&&this.live&&!this.state.estop;
      const d=this.drag={u,v,x:this.dx,y:this.dy,hold:grab(u,v),grab:grab(u,v),at:performance.now(),moved:false,hit};
      d.hold=false;
      if(e.ctrlKey&&this.mode==='3d')d.spin=[...this.cam];
      else if(free&&hit?.kind==='device'&&hit.data.online)d.want='send';
      else if(free&&hit?.data.kind==='block')d.want='shove';
      else if(free&&(this.tool||e.shiftKey))begin('box');
      else if(free){d.hold=true;d.timer=setTimeout(()=>{if(this.drag===d&&!d.moved){begin('box');update(d.lu??u,d.lv??v)}},320)}
      this.setOrbit(false);this.inertia=0;
      if(!d.act&&!d.want&&!d.spin&&this.mode==='3d'&&this.outside(d.grab)){d.table=[...this.cam];d.base=this.view;d.hold=false;clearTimeout(d.timer);el.classList.add('turning')}
      this.pendingOrder=null;
      this.handlers.clear();this.handlers.hint(null);this.draw();
    });
    el.addEventListener('pointermove',e=>{
      const [u,v]=local(e),d=this.drag;
      if(!d){this.hover(u,v);return}
      d.lu=u;d.lv=v;
      if(d.act){update(u,v);return}
      if(Math.hypot(d.u-u,d.v-v)>(d.want?7:4)){
        if(d.want){
          if(d.want==='send')d.id=d.hit.data.id;else{d.id=d.hit.data.id;d.item=d.hit.data}
          begin(d.want);update(u,v);return;
        }
        d.moved=true;d.hold=false;clearTimeout(d.timer);
      }
      if(!d.moved)return;
      if(this.follow&&!d.spin&&!d.table){this.follow=null;this.handlers.follow?.(null)}
      if(d.table){
        const p=d.base.locate(u,v),a=Math.atan2(d.grab.y,d.grab.x)-Math.atan2(p.y,p.x),t=performance.now(),b=Math.atan2(Math.sin(a),Math.cos(a));
        if(d.turnAt)d.rate=.5*(d.rate||0)+.5*Math.atan2(Math.sin(b-d.last),Math.cos(b-d.last))/Math.max(.008,(t-d.turnAt)/1000);
        d.last=b;d.turnAt=t;this.rotate(b,d.table);
      }else if(d.spin){this.spun=true;this.cam=[this.cam[0],this.cam[1],this.cam[2],d.spin[3]+(u-d.u)*.0062,bound(d.spin[4]+(v-d.v)*.005,.34,1.56)];this.handlers.turned?.(this.cam[3])}
      else if(this.mode==='3d'){const p=this.locate(u,v);this.cam[0]=bound(this.cam[0]+d.grab.x-p.x,-25,25);this.cam[1]=bound(this.cam[1]+d.grab.y-p.y,-22,20);this.view=this.viewOf(this.cam,this.width,this.height,this.midX,this.midY)}
      else{this.dx=d.x+u-d.u;this.dy=d.y+v-d.v}
      el.classList.add('dragging');this.moved=true;this.draw();
    });
    el.addEventListener('pointerup',e=>{
      const d=this.drag;this.drag=null;clearTimeout(d?.timer);el.classList.remove('dragging','ordering','turning');
      if(!d)return;
      const [u,v]=local(e);
      if(d.act){
        if(d.act==='box'){
          const b=d.box;
          // 只长按没拖开时，以按下点为中心取 8 m 见方
          if(Math.abs(b.x1-b.x0)<1.2||Math.abs(b.y1-b.y0)<1.2){const x=bound(b.x0,-20.5,20.5),y=bound(b.y0,-15.5,15.5);d.box={x0:x-4,y0:y-4,x1:x+4,y1:y+4}}
        }
        if(d.act==='shove'&&!d.plan?.ok||d.act==='send'&&this.hitAt(u,v)?.data.id===d.id&&!d.to){this.draw();return}
        this.pendingOrder=d;this.draw();this.handlers.order(d,u,v);return;
      }
      if(d.table&&d.moved&&performance.now()-d.turnAt<90&&!calm()){this.inertia=bound(d.rate||0,-3,3);this.spunAt=0}
      this.draw();
      if(d.spin||d.moved)return;
      this.handlers.click(this.locate(u,v),this.hitAt(u,v));
    });
    el.addEventListener('pointercancel',()=>{clearTimeout(this.drag?.timer);this.drag=null;el.classList.remove('dragging','ordering','turning');this.draw()});
    el.addEventListener('pointerleave',()=>this.handlers.hint(null));
    el.addEventListener('contextmenu',e=>{
      e.preventDefault();
      if(this.spun){this.spun=false;return}
      const [u,v]=local(e);this.handlers.hint(null);
      this.handlers.menu(this.locate(u,v),u,v);
    });
    el.addEventListener('keydown',e=>{
      if(e.key==='+'||e.key==='=')this.magnify(1.3);
      if(e.key==='-')this.magnify(1/1.3);
      if(e.key==='0')this.fit();
      if(this.mode==='3d'&&e.key.toLowerCase()==='q')this.turn(.4);
      if(this.mode==='3d'&&e.key.toLowerCase()==='e')this.turn(-.4);
    });
  }
  hover(u,v){
    const pos=this.locate(u,v),hit=this.hitAt(u,v);
    this.el.classList.toggle('hit',!!hit&&!this.el.classList.contains('placing'));
    this.handlers.hint(pos,hit,u,v);
  }
  // 只有画面确实在变化时才持续出帧，空闲时停止循环。
  draw(){
    if(this.raf)return;
    this.raf=requestAnimationFrame(now=>{
      this.raf=0;
      if(now-(this.painted||0)<this.budget-4){this.draw();return}
      this.paint(now);
      if(this.moving(now))this.draw();
    });
  }
  moving(now){
    if(this.mode==='3d'&&(this.stage.heat||this.stage.busy||this.stage.chasing||this.orbit||this.inertia)||this.drag?.hold)return true;
    if(this.flight||this.fresh.length||[...this.poses.values()].some(p=>now-p.at<p.span))return true;
    if([...this.pings.values()].some(t=>now-t<2600)||now-(this.lockAt||-1e4)<500)return true;
    if(calm()||!this.live||this.state.estop)return false;
    return this.state.devices.some(d=>d.online&&(d.speed>0||d.arm||d.state==='询问'||(d.id==='uav'&&d.z>.6)))||this.state.targets.some(t=>t.kind==='signal'&&!t.rejected)||this.mode==='3d'&&!!this.stage.fires?.length;
  }
  /* 绘图基元 */
  text(label,x,y,color,size=12,align='left',font=NAMEFONT,weight='normal'){
    const c=this.ctx;c.font=weight+' '+size+'px '+font;c.textAlign=align;c.textBaseline='middle';c.fillStyle=color;c.fillText(label,x,y);
  }
  line(x,y,a,b,color,width=1){const c=this.ctx;c.beginPath();c.moveTo(x,y);c.lineTo(a,b);c.strokeStyle=color;c.lineWidth=width;c.stroke()}
  circle(x,y,r,bg,stroke,width=1){
    const c=this.ctx;c.beginPath();c.arc(x,y,Math.max(0,r),0,2*Math.PI);
    if(bg){c.fillStyle=bg;c.fill()}
    if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke()}
  }
  route(pts,color,width,dash=[],offset=0){
    if(!Array.isArray(pts)||pts.length<2)return;
    const c=this.ctx;c.beginPath();c.lineJoin='round';c.lineCap=dash.length?'butt':'round';
    pts.forEach((p,i)=>{const q=this.project(...p);i?c.lineTo(...q):c.moveTo(...q)});
    c.setLineDash(dash);c.lineDashOffset=offset;c.strokeStyle=color;c.lineWidth=width;c.stroke();c.setLineDash([]);
  }
  brackets(u,v,r,color,width=1.6,len=.42){
    const c=this.ctx,k=r*len;c.beginPath();
    for(const i of [-1,1])for(const j of [-1,1]){c.moveTo(u+i*r,v+j*(r-k));c.lineTo(u+i*r,v+j*r);c.lineTo(u+i*(r-k),v+j*r)}
    c.strokeStyle=color;c.lineWidth=width;c.stroke();
  }
  /* 静态底图。视角、栅格或图层变化时才重绘 */
  drawBase(W,H,dpr){
    const key=[W,H,dpr,this.scale,this.cx,this.cy,this.reference,this.version,!!this.lit].join();
    if(this.key===key)return;
    this.key=key;
    const PW=Math.round(W*dpr),PH=Math.round(H*dpr);
    for(const cv of [this.base,this.scratch])if(cv.width!==PW||cv.height!==PH){cv.width=PW;cv.height=PH}
    const c=this.base.getContext('2d'),s=this.scratch.getContext('2d'),S=this.scale,[L,T]=this.project(-25,20),w=50*S,h=40*S;
    c.setTransform(dpr,0,0,dpr,0,0);
    c.fillStyle='#0b0e11';c.fillRect(0,0,W,H);
    c.fillStyle='#10151a';c.fillRect(L,T,w,h);
    // 未探索区的斜纹与测量十字
    c.save();c.beginPath();c.rect(L,T,w,h);c.clip();
    c.beginPath();for(let x=L-h;x<L+w;x+=9){c.moveTo(x,T+h);c.lineTo(x+h,T)}
    c.strokeStyle='#ffffff07';c.lineWidth=1;c.stroke();
    c.beginPath();
    for(let i=-20;i<=20;i+=5)for(let j=-15;j<=15;j+=5){const [u,v]=this.project(i,j);c.moveTo(u-3,v);c.lineTo(u+3,v);c.moveTo(u,v-3);c.lineTo(u,v+3)}
    c.strokeStyle='#33404b';c.stroke();c.restore();
    if(this.codes){
      const lay=(img,mask,alpha=1)=>{
        s.setTransform(1,0,0,1,0,0);s.globalCompositeOperation='source-over';s.clearRect(0,0,PW,PH);
        s.setTransform(dpr,0,0,dpr,0,0);s.imageSmoothingEnabled=true;s.imageSmoothingQuality='medium';
        if(typeof img==='string'){s.fillStyle=img;s.fillRect(L,T,w,h)}else s.drawImage(img,L,T,w,h);
        s.globalCompositeOperation='destination-in';s.drawImage(mask,L,T,w,h);
        c.globalAlpha=alpha;c.drawImage(this.scratch,0,0,W,H);c.globalAlpha=1;
      };
      const photo=this.reference&&this.lit;
      lay(photo?this.dim:'#1c2c3b',this.maskAir);
      lay(photo?this.lit:'#3f5058',this.maskGround);
      c.imageSmoothingEnabled=false;
      c.globalAlpha=photo?.13:.5;c.drawImage(this.edges,L,T,w,h);
      c.globalAlpha=photo?.8:.95;c.drawImage(this.cells,L,T,w,h);
      c.globalAlpha=1;c.imageSmoothingEnabled=true;
    }
    c.strokeStyle='#4a5965';c.lineWidth=1;c.strokeRect(L+.5,T+.5,w-1,h-1);
  }
  paint(now){
    this.painted=now;
    const W=this.width=this.el.clientWidth,H=this.height=this.el.clientHeight;
    if(W<88||H<82)return;
    const began=performance.now(),dpr=Math.min(2,window.devicePixelRatio||1),c=this.ctx;
    if(this.el.width!==Math.round(W*dpr)||this.el.height!==Math.round(H*dpr)){this.el.width=Math.round(W*dpr);this.el.height=Math.round(H*dpr)}
    if(this.mode==='3d'){
      try{this.paint3d(now,W,H,dpr)}catch(err){console.error(err);this.stage.ok=false;this.handlers.lost?.();return}
      this.cost=this.cost*.92+(performance.now()-began)*.08;
      this.budget=this.busy?90:this.cost>14?66:this.flight||this.drag||this.lensDrag?16:this.orbit||this.inertia||this.stage.heat?33:50;
      return;
    }
    const top=W<560?44:52,bottom=24;
    this.midY=(top+H-bottom)/2;
    this.unit=Math.min((W-24)/50,(H-top-bottom)/40);
    // 左侧留出图例的位置，放得下时整图右移。
    const half=25*this.unit,gutter=this.gutter||0;
    this.midX=Math.max(W/2,Math.min(gutter+half,W-half-52));
    if(this.flight){
      const f=this.flight,k=bound((now-f.at)/560,0,1),e=ease(k);
      [this.dx,this.dy,this.zoom]=f.from.map((v,i)=>v+(f.to[i]-v)*e);
      if(k>=1)this.flight=null;
    }else if(this.follow&&!this.drag){
      const p=this.pose(this.follow,now),S=this.unit*this.zoom;
      if(p){this.dx=-p.x*S;this.dy=p.y*S}
    }
    const S=this.scale=this.unit*this.zoom,spare=this.zoom>1?60:15;
    this.dx=bound(this.dx,-Math.max(0,25*S-W/2+spare),Math.max(0,25*S-W/2+spare));
    this.dy=bound(this.dy,-Math.max(0,20*S-H/2+spare),Math.max(0,20*S-H/2+spare));
    this.cx=Math.round(this.midX+this.dx);this.cy=Math.round(this.midY+this.dy);
    this.drawBase(W,H,dpr);
    c.setTransform(1,0,0,1,0,0);c.drawImage(this.base,0,0);
    c.setTransform(dpr,0,0,dpr,0,0);
    const f=this.f=bound(Math.round(W/78),12,15),[L,T]=this.project(-25,20),[R,B]=this.project(25,-20);
    const beat=calm()||!this.live||this.state.estop?0:now/1000;
    // 新观测辉光
    this.fresh=this.fresh.filter(q=>now-q.at<1500);
    if(this.fresh.length){
      c.save();c.globalCompositeOperation='lighter';c.imageSmoothingEnabled=true;
      for(const q of this.fresh){c.globalAlpha=.62*(1-(now-q.at)/1500)**1.6;c.drawImage(q.cv,L,T,50*S,40*S)}
      c.restore();
    }
    this.frame(L,T,R,B,W,H,f,S);
    c.save();c.beginPath();c.rect(L,T,50*S,40*S);c.clip();
    if(this.layers.targets)for(const t of this.state.targets)if(!t.rejected)this.hazard(t,S);
    this.zones(S,f,L,T,R,B);
    const units=this.state.devices.map(d=>({d,p:this.pose(d.id,now)})).filter(q=>q.p);
    if(this.layers.view)for(const q of units)this.sight(q,S);
    for(const {d,p} of units){
      const active=this.state.selected===d.id;
      if(this.layers.tracks)this.track(d,p,active);
      if(this.layers.paths&&d.path?.length&&d.online){
        const path=[[p.x,p.y],...d.path],flow=d.speed>0?-beat*22%20:0;
        this.route(path,'#0b0e11b0',active?5.5:4.5);
        this.route(path,BRIGHT[d.id],active?2.4:1.8,[9,6],flow);
        const [u,v]=this.project(...d.path.at(-1));
        this.circle(u,v,5.5,'#0b0e11d0',BRIGHT[d.id],1.6);this.circle(u,v,1.8,BRIGHT[d.id]);
      }
    }
    c.restore();
    const marks=[];
    if(this.layers.targets)for(const t of this.state.targets){
      if(t.rejected||!Number.isFinite(t.x)||!Number.isFinite(t.y))continue;
      const [u,v]=this.project(t.x,t.y);
      marks.push({u,v,kind:'target',data:t,label:t.id});
    }
    for(const {d,p} of units){
      const [u,v]=this.project(p.x,p.y);
      marks.push({u,v,kind:'device',data:d,pose:p,label:CODES[d.id]});
    }
    this.hits=marks.filter(p=>p.u>=-8&&p.v>=-8&&p.u<=W+8&&p.v<=H+8);
    for(const p of this.hits)if(p.kind==='device'&&p.data.state==='询问')this.voice(p,beat);
    this.labels(W,H,f);
    for(const p of this.hits)if(p.kind==='target')this.marker(p,beat,now);
    for(const p of this.hits)if(p.kind==='device')this.vehicle(p,beat);
    for(const [id,at] of this.pings){
      const k=(now-at)/2600,pt=this.hits.find(p=>p.data.id===id);
      if(k>=1){this.pings.delete(id);continue}
      if(pt)for(const lag of [0,.16,.32]){const q=(k-lag)/.6;if(q>0&&q<1)this.circle(pt.u,pt.v,14+ease(q)*70,null,'rgba(255,240,220,'+(.85*(1-q)).toFixed(3)+')',2)}
    }
    this.gesture(W,H,f,now);
    // 出帧预算随实际耗时放宽，不与仿真和识别抢资源。
    this.cost=this.cost*.92+(performance.now()-began)*.08;
    this.budget=this.busy?90:this.cost>14?66:this.flight||this.drag?33:50;
  }
  frame(L,T,R,B,W,H,f,S){
    if(L>=22)for(let i=-15;i<=15;i+=5)this.text(i,L-7,this.cy-i*S,'#6d7c88',11,'right',NUMFONT);
    const length=S>60?1:S>28?2:5,w=length*S,x=W-w-14,y=H-10;
    if(B+15<=H)for(let i=-20;i<=20;i+=5)if(i&&this.cx+i*S<x-46)this.text(i,this.cx+i*S,B+11,'#6d7c88',11,'center',NUMFONT);
    if(B+15<=H)this.text('基地',this.cx,B+11,'#c9d1d6',12,'center');
    // 比例尺
    this.ctx.fillStyle='#0b0e11c4';this.ctx.fillRect(x-42,H-24,w+56,24);
    this.line(x,y,x+w,y,'#8b9aa5',1.4);this.line(x,y-4,x,y+.7,'#8b9aa5',1.4);this.line(x+w,y-4,x+w,y+.7,'#8b9aa5',1.4);
    this.text(length+' m',x-7,y-3,'#a9b5bd',11,'right',NUMFONT);
  }
  zones(S,f,L,T,R,B){
    if(this.zoneHint){
      const i='BD'.includes(this.zoneHint)?1:0,j='CD'.includes(this.zoneHint)?1:0,x=i?this.cx:L,y=j?this.cy:T,c=this.ctx;
      c.fillStyle='#ffffff12';c.fillRect(x,y,25*S,20*S);c.strokeStyle='#e9e6dd88';c.lineWidth=1.5;c.strokeRect(x+2,y+2,25*S-4,20*S-4);
    }
    if(!this.layers.zones)return;
    const c=this.ctx;
    c.setLineDash([2,6]);this.line(this.cx,T,this.cx,B,'#ffffff30');this.line(L,this.cy,R,this.cy,'#ffffff30');c.setLineDash([]);
    for(const [z,x,y] of [['A',0,0],['B',1,0],['C',0,1],['D',1,1]]){
      const name=ZONE_NAMES[z],h=f+11,w=f*(name.length+1)+22,u=x?R-w:L,v=y?B-h:T;
      c.fillStyle='#0b0e11c4';c.fillRect(u,v,w,h);
      this.text(z,u+9,v+h/2+.5,'#f1eee6',f+1,'left',NUMFONT,600);
      this.text(name,u+f+14,v+h/2+.5,'#b3bec5',f,'left');
    }
  }
  hazard(t,S){
    const [u,v]=this.project(t.x,t.y),c=this.ctx,r=RISK[t.kind];
    if(t.kind==='block'){
      c.save();c.translate(u,v);c.rotate(-(Number(t.yaw)||0));
      c.fillStyle='#e0a03b55';c.strokeStyle='#ffc35c';c.lineWidth=1.4;
      c.fillRect(-1.4*S,-.5*S,2.8*S,S);c.strokeRect(-1.4*S,-.5*S,2.8*S,S);c.restore();return;
    }
    if(!r)return;
    const hue=t.kind==='fire'?'255,96,52':'242,179,61';
    c.save();c.beginPath();c.arc(u,v,r[1]*S,0,2*Math.PI);c.fillStyle='rgba('+hue+',.09)';c.fill();c.clip();
    c.beginPath();for(let x=-2*r[1]*S;x<2*r[1]*S;x+=10){c.moveTo(u+x,v+r[1]*S);c.lineTo(u+x+2*r[1]*S,v-r[1]*S)}
    c.strokeStyle='rgba('+hue+',.2)';c.lineWidth=1.5;c.stroke();c.restore();
    c.setLineDash([5,4]);this.circle(u,v,r[1]*S,null,'rgba('+hue+',.62)',1.2);c.setLineDash([]);
    this.circle(u,v,r[0]*S,'rgba('+hue+',.16)','rgba('+hue+',.85)',1.3);
  }
  // 相机覆盖范围。无人机为正下视投影，地面车画出前视视场角与近距复核距离。
  sight({d,p},S){
    if(!d.online||!this.live)return;
    const c=this.ctx,[u,v]=this.project(p.x,p.y),color=TEAM[d.id];
    c.save();c.translate(u,v);c.rotate(-p.yaw);
    if(d.id==='uav'){
      if(p.z>=5){
        const a=(p.z-.16)*Math.tan(CAMERA.uav/2)*S,b=a*.75;
        c.fillStyle='#ffb27a14';c.fillRect(-b,-a,2*b,2*a);
        c.beginPath();const k=Math.min(16,b*.35);
        for(const i of [-1,1])for(const j of [-1,1]){c.moveTo(i*b,j*(a-k));c.lineTo(i*b,j*a);c.lineTo(i*(b-k),j*a)}
        c.strokeStyle='#ffb27ae0';c.lineWidth=1.6;c.stroke();
        c.strokeStyle='#ffb27a38';c.lineWidth=1;c.strokeRect(-b,-a,2*b,2*a);
      }
    }else{
      const r=CLOSE_RANGE*S,g=c.createRadialGradient(0,0,0,0,0,r);
      g.addColorStop(0,color+'88');g.addColorStop(1,color+'10');
      c.beginPath();c.moveTo(0,0);c.arc(0,0,r,-CAMERA.ground/2,CAMERA.ground/2);c.closePath();c.fillStyle=g;c.fill();
    }
    c.restore();
  }
  track(d,p,active){
    const t=Array.isArray(d.trail)?d.trail:[];if(!t.length)return;
    const pts=[...t,[p.x,p.y]],parts=6,step=Math.ceil(pts.length/parts),color=TEAM[d.id];
    for(let i=0;i<parts;i++){
      const seg=pts.slice(i*step,(i+1)*step+1);if(seg.length<2)continue;
      const a=Math.round((.22+.78*(i+1)/parts)*(active?255:205)).toString(16).padStart(2,'0');
      this.route(seg,color+a,active?2.6:1.9);
    }
  }
  // 设备正在询问时，声波从车辆传向目标。
  voice(p,beat){
    const t=this.hits.find(q=>q.kind==='target'&&q.data.id===p.data.target);if(!t)return;
    const c=this.ctx,a=Math.atan2(t.v-p.v,t.u-p.u),d=Math.hypot(t.u-p.u,t.v-p.v);
    for(let i=0;i<4;i++){
      const k=(beat*.8+i/4)%1,r=16+k*Math.max(20,d-10);
      c.beginPath();c.arc(p.u,p.v,r,a-.5,a+.5);c.strokeStyle='rgba(240,236,226,'+(.85*Math.sin(Math.PI*k)).toFixed(2)+')';c.lineWidth=2;c.stroke();
    }
  }
  labels(W,H,f,box){
    const placed=box?[]:[{x:W-54,y:H-230,w:54,h:230},{x:0,y:0,w:W,h:44}];
    const size=f-1,c=this.ctx,free=(x,y,w,h)=>x>3&&y>3&&x+w<W-3&&y+h<H-3&&!placed.some(q=>x<q.x+q.w+2&&x+w+2>q.x&&y<q.y+q.h+2&&y+h+2>q.y)&&!this.hits.some(q=>q.u>x-13&&q.u<x+w+13&&q.v>y-13&&q.v<y+h+13);
    for(const pt of this.hits){
      const {u,v,kind,data}=pt,unit=kind==='device',active=data.id===this.highlightId||data.id===this.state.focus||data.id===this.viewing;
      const chosen=unit&&this.state.selected===data.id,extra=chosen?data.state:'';
      c.font='600 '+size+'px '+NUMFONT;let w=c.measureText(pt.label).width+(unit?17:14);
      c.font=size+'px '+NAMEFONT;if(extra)w+=c.measureText(extra).width+7;
      w=Math.ceil(w);const h=f+7,g=19;
      const spots=[[u+g,v-h/2],[u-w-g,v-h/2],[u-w/2,v-h-g],[u-w/2,v+g],[u+g-4,v-h-9],[u-w-g+4,v-h-9],[u+g-4,v+9],[u-w-g+4,v+9],[u+g+18,v-h/2],[u-w-g-18,v-h/2],[u-w/2,v-h-g-20],[u-w/2,v+g+20]];
      // 优先沿用上一帧的位置，避免标签来回跳动。
      const last=this.places.get(data.id);
      let k=last!=null&&free(...spots[last],w,h)?last:spots.findIndex(q=>free(...q,w,h));
      if(k<0)continue;
      this.places.set(data.id,k);
      const [x,y]=spots[k];pt.rect={x,y,w,h};placed.push(pt.rect);
      const tone=unit?TEAM[data.id]:this.tone(data);
      if(k>7)this.line(u,v,bound(u,x,x+w),bound(v,y,y+h),'#e9e6dd70',1);
      c.beginPath();c.roundRect(x,y,w,h,2);c.fillStyle=active?'#f1eee6':'#0d1216e6';c.fill();
      if(unit){c.fillStyle=data.online?tone:'#73808a';c.fillRect(x,y,3,h)}
      this.text(pt.label,x+(unit?10:7),y+h/2+.5,active?'#11161a':'#f1eee6',size,'left',NUMFONT,600);
      if(extra)this.text(extra,x+w-7,y+h/2+.5,active?'#11161a':BRIGHT[data.id],size,'right');
    }
  }
  tone(t){return t.status==='已移开'?'#9fb0a8':isRisk(t)?t.kind==='fire'?'#ff6034':'#f2b33d':t.confirmed?'#58c78f':t.kind==='signal'?'#e9e6dd':'#ef3f4d'}
  vehicle({u,v,data:d,pose}){
    const c=this.ctx,on=d.online&&this.live,color=on?TEAM[d.id]:'#66727c',active=this.state.selected===d.id,beat=arguments[1];
    const r=Math.max(13,Math.min(30,.62*this.scale));
    if(active){
      this.circle(u,v,r+8,color+'22',BRIGHT[d.id]||color,1.5);
      c.save();c.translate(u,v);c.rotate(-pose.yaw);c.beginPath();c.moveTo(r+15,0);c.lineTo(r+8.5,-4.5);c.lineTo(r+8.5,4.5);c.closePath();c.fillStyle=BRIGHT[d.id]||color;c.fill();c.restore();
    }
    c.save();
    if(d.id==='uav'){
      const lift=bound(pose.z,0,10)*.9;
      c.save();c.translate(u+lift,v+lift);c.rotate(-pose.yaw);c.globalAlpha=.4;c.fillStyle='#000';
      for(const i of [-1,1])for(const j of [-1,1]){c.beginPath();c.arc(i*r*.62,j*r*.62,r*.42,0,7);c.fill()}
      c.restore();
      c.translate(u,v);c.rotate(-pose.yaw);
      c.strokeStyle='#dfe4e6';c.lineWidth=r*.17;c.beginPath();c.moveTo(-r*.62,-r*.62);c.lineTo(r*.62,r*.62);c.moveTo(-r*.62,r*.62);c.lineTo(r*.62,-r*.62);c.stroke();
      const spin=on&&pose.z>.6?beat*19:.6;
      for(const i of [-1,1])for(const j of [-1,1]){
        const x=i*r*.62,y=j*r*.62;
        c.beginPath();c.arc(x,y,r*.42,0,7);c.fillStyle=i>0?color+'77':'#dfe4e655';c.fill();c.strokeStyle=i>0?BRIGHT.uav:'#eef1f2';c.lineWidth=1.2;c.stroke();
        c.beginPath();c.moveTo(x-Math.cos(spin*i*j)*r*.36,y-Math.sin(spin*i*j)*r*.36);c.lineTo(x+Math.cos(spin*i*j)*r*.36,y+Math.sin(spin*i*j)*r*.36);c.strokeStyle='#10161b';c.lineWidth=1.7;c.stroke();
      }
      c.beginPath();c.roundRect(-r*.36,-r*.27,r*.76,r*.54,2);c.fillStyle=color;c.fill();c.strokeStyle='#fff3e8';c.lineWidth=1;c.stroke();
    }else{
      c.translate(u,v);c.rotate(-pose.yaw);
      c.shadowColor='#000a';c.shadowBlur=7;c.shadowOffsetY=2;
      c.beginPath();c.roundRect(-r*.88,-r*.8,r*1.76,r*1.6,3);c.fillStyle='#161d23';c.fill();c.shadowColor='transparent';
      c.fillStyle='#4d5a65';for(const j of [-1,1])for(let i=-3;i<=3;i++)c.fillRect(i*r*.235-r*.05,j*r*.64-r*.13,r*.1,r*.26);
      c.beginPath();c.roundRect(-r*.72,-r*.47,r*1.42,r*.94,2);c.fillStyle=color;c.fill();c.strokeStyle='#f3f6f6cc';c.lineWidth=1;c.stroke();
      c.beginPath();c.arc(-r*.2,0,r*.24,0,7);c.fillStyle='#12181d';c.fill();c.strokeStyle='#e7ecee';c.stroke();
      c.fillStyle='#f3f6f6';c.beginPath();c.moveTo(r*.58,0);c.lineTo(r*.22,-r*.27);c.lineTo(r*.22,r*.27);c.closePath();c.fill();
    }
    c.restore();
    if(!d.online){this.line(u-r*.8,v-r*.8,u+r*.8,v+r*.8,'#ff5a66',2.4);this.line(u-r*.8,v+r*.8,u+r*.8,v-r*.8,'#ff5a66',2.4)}
  }
  marker({u,v,data:t},beat,now){
    const c=this.ctx,color=this.tone(t),active=t.id===this.highlightId||t.id===this.state.focus||t.id===this.viewing;
    if(t.kind==='signal'){
      // 演练规定的定位偏差，不是置信区间。三维视图里画在地面上。
      if(this.mode!=='3d'){c.setLineDash([4,3]);this.circle(u,v,.95*this.scale,'#e9e6dd1a','#e9e6ddc0',1.3);c.setLineDash([])}
      if(beat&&this.mode!=='3d'){const k=beat*.55%1;this.circle(u,v,8+k*(.95*this.scale+10),null,'rgba(241,238,230,'+(.75*(1-k)).toFixed(2)+')',1.6)}
      this.circle(u,v,8.5,'#11161a','#f1eee6',1.6);this.circle(u,v,3,'#f1eee6');
    }else if(isRisk(t)){
      c.beginPath();c.moveTo(u,v-10.5);c.lineTo(u-10.5,v+8);c.lineTo(u+10.5,v+8);c.closePath();c.lineJoin='round';
      c.fillStyle=color;c.fill();c.strokeStyle='#11161a';c.lineWidth=2;c.stroke();
      if(t.kind==='block'){this.line(u-2.8,v-.2,u+2.8,v+5.2,'#221300',2);this.line(u-2.8,v+5.2,u+2.8,v-.2,'#221300',2)}
      else if(t.kind==='fire')this.text('火',u,v+3,'#250800',10,'center',NAMEFONT,700);
      else{this.line(u,v-4,u,v+2,'#221300',2.2);this.circle(u,v+5,1.2,'#221300')}
    }else{
      const s=9.5;
      c.beginPath();c.roundRect(u-s,v-s,2*s,2*s,3);c.fillStyle=t.confirmed?color:'#f6f3ec';c.fill();c.strokeStyle='#11161a';c.lineWidth=2;c.stroke();
      c.fillStyle=t.confirmed?'#0c2216':'#d9202f';
      if(t.confirmed){c.beginPath();c.moveTo(u-4.6,v+.2);c.lineTo(u-1.2,v+3.8);c.lineTo(u+5,v-3.8);c.strokeStyle='#0c2216';c.lineWidth=2.6;c.stroke()}
      else{c.fillRect(u-1.9,v-6,3.8,12);c.fillRect(u-6,v-1.9,12,3.8)}
      if(t.priority==='高'&&!['已支援'].includes(t.status)&&!t.confirmed)this.circle(u,v,15.5,null,'#ef3f4d',1.8);
    }
    if(active&&this.mode!=='3d'){
      const k=calm()?1:ease(bound((now-(this.lockAt||0))/420,0,1));
      this.brackets(u,v,20+(1-k)*42,'rgba(241,238,230,'+(.35+.65*k).toFixed(2)+')',2);
    }
  }
}
