// 用无头 Edge 打开测试台并截图。独立用户目录，不碰日常浏览器。
import {spawn,execFileSync} from 'node:child_process';
import {mkdtempSync,readFileSync,writeFileSync,existsSync,mkdirSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,dirname} from 'node:path';
import http from 'node:http';
import net from 'node:net';
import {randomBytes} from 'node:crypto';
const EDGE='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
export const sleep=ms=>new Promise(r=>setTimeout(r,ms));
export function remote(port,body){
  return new Promise((ok,no)=>{const d=Buffer.from(JSON.stringify(body));const r=http.request({host:'127.0.0.1',port,method:'POST',headers:{'Content-Length':d.length}},s=>{let t='';s.setEncoding('utf8');s.on('data',x=>t+=x);s.on('end',()=>ok(JSON.parse(t)))});r.on('error',no);r.end(d)});
}
// Node 19 没有内置 WebSocket，这里只实现 CDP 用得到的部分。
class Socket{
  constructor(url){
    const u=new URL(url);this.buf=Buffer.alloc(0);this.parts=[];this.on=()=>{};
    this.ready=new Promise(ok=>{
      this.s=net.connect(+u.port,u.hostname,()=>this.s.write(`GET ${u.pathname} HTTP/1.1\r\nHost: ${u.host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: ${randomBytes(16).toString('base64')}\r\n\r\n`));
      this.s.on('error',()=>{});
      let open=false;
      this.s.on('data',d=>{
        this.buf=Buffer.concat([this.buf,d]);
        if(!open){const i=this.buf.indexOf('\r\n\r\n');if(i<0)return;this.buf=this.buf.subarray(i+4);open=true;ok()}
        this.read();
      });
    });
  }
  read(){
    for(;;){
      const b=this.buf;if(b.length<2)return;
      let n=b[1]&127,o=2;
      if(n===126){if(b.length<4)return;n=b.readUInt16BE(2);o=4}else if(n===127){if(b.length<10)return;n=Number(b.readBigUInt64BE(2));o=10}
      if(b.length<o+n)return;
      this.parts.push(b.subarray(o,o+n));this.buf=b.subarray(o+n);
      if(b[0]&128){const t=Buffer.concat(this.parts).toString();this.parts=[];if((b[0]&15)<8)this.on(t)}
    }
  }
  send(t){
    const d=Buffer.from(t),m=randomBytes(4);let h;
    if(d.length<126)h=Buffer.from([129,128|d.length]);else if(d.length<65536){h=Buffer.alloc(4);h[0]=129;h[1]=254;h.writeUInt16BE(d.length,2)}else{h=Buffer.alloc(10);h[0]=129;h[1]=255;h.writeBigUInt64BE(BigInt(d.length),2)}
    for(let i=0;i<d.length;i++)d[i]^=m[i&3];
    this.s.write(Buffer.concat([h,m,d]));
  }
}
export async function browser({gpu=true}={}){
  const profile=mkdtempSync(join(tmpdir(),'rescuebot-edge-'));
  const p=spawn(EDGE,['--headless=new',...(gpu?[]:['--disable-gpu']),'--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-sync','--disable-component-update','--hide-scrollbars=false','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
  const pf=join(profile,'DevToolsActivePort');
  for(let i=0;i<100&&!existsSync(pf);i++)await sleep(100);
  const port=readFileSync(pf,'utf8').split('\n')[0];
  const list=await new Promise(ok=>http.get({host:'127.0.0.1',port,path:'/json/list'},s=>{let t='';s.on('data',x=>t+=x);s.on('end',()=>ok(JSON.parse(t)))}));
  const ws=new Socket(list.find(x=>x.type==='page').webSocketDebuggerUrl);await ws.ready;
  let seq=0;const wait=new Map(),errors=[];
  ws.on=t=>{const m=JSON.parse(t);
    if(m.id){const w=wait.get(m.id);wait.delete(m.id);m.error?w[1](Error(JSON.stringify(m.error))):w[0](m.result)}
    else if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
    else if(m.method==='Log.entryAdded'&&m.params.entry.level==='error')errors.push(m.params.entry.text+' '+(m.params.entry.url||''));
  };
  const rpc=(method,params={})=>new Promise((ok,no)=>{wait.set(++seq,[ok,no]);ws.send(JSON.stringify({id:seq,method,params}))});
  await rpc('Runtime.enable');await rpc('Page.enable');await rpc('Log.enable');
  // Edge 启动后可能自我重启，spawn 得到的 PID 会失效，向浏览器查询真实 PID
  const real=await (async()=>{try{
    const v=await new Promise((ok,no)=>http.get({host:'127.0.0.1',port,path:'/json/version'},r=>{let t='';r.on('data',x=>t+=x);r.on('end',()=>ok(JSON.parse(t)))}).on('error',no));
    const q=new Socket(v.webSocketDebuggerUrl);await q.ready;
    return await new Promise(ok=>{q.on=t=>ok(JSON.parse(t).result?.processInfo?.find(x=>x.type==='browser')?.id);q.send(JSON.stringify({id:1,method:'SystemInfo.getProcessInfo'}));setTimeout(ok,3000)});
  }catch{}})();
  const js=async expression=>{const r=await rpc('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value};
  return {rpc,js,errors,
    size:(width,height,scale=1)=>rpc('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:scale,mobile:false}),
    go:url=>rpc('Page.navigate',{url}),
    async shot(file,clip){mkdirSync(dirname(file),{recursive:true});const r=await rpc('Page.captureScreenshot',{format:file.endsWith('jpg')?'jpeg':'png',...(file.endsWith('jpg')?{quality:90}:{}),...(clip?{clip:{scale:1,...clip}}:{})});writeFileSync(file,Buffer.from(r.data,'base64'))},
    async mouse(type,x,y,o={}){await rpc('Input.dispatchMouseEvent',{type,x,y,...o})},
    async click(x,y,button='left'){for(const type of ['mouseMoved','mousePressed','mouseReleased'])await rpc('Input.dispatchMouseEvent',{type,x,y,button,buttons:type==='mousePressed'?1:0,clickCount:1})},
    // Windows 上直接 kill 只结束外壳，渲染子进程会残留，所以连同进程树一起结束
    close(){for(const id of new Set([real,p.pid]))if(id)try{execFileSync('taskkill',['/PID',String(id),'/T','/F'],{stdio:'ignore'})}catch{}try{rmSync(profile,{recursive:true,force:true,maxRetries:3})}catch{}}};
}
