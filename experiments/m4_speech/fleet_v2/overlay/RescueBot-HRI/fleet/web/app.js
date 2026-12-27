"use strict";
const $=id=>document.getElementById(id);
const qa=(sel,root=document)=>Array.from(root.querySelectorAll(sel));
const paths={
  graph:'M3 3v18h18M8 17v-4m5 4V6m5 11V9',
  timer:'M19 13a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM9 2h5m-2.5 0v3.5m6 2L20 5M11.5 9v4l3 1.5',
  check:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M7.5 12l3 3 6-6',
  ratio:'M3 10V5h5m8 0h5v5m0 4v5h-5m-8 0H3v-5M8 9h8v6H8z',
  next:'m9 6 6 6-6 6',
  speed:'M3 18a10 10 0 1 1 18 0M12 14l5-6M14 14a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  cube:'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10',
  file:'M6 3h8l5 5v13H5V3z M14 3v6h5 M9 13h6m-6 4h4',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M9 9a3 3 0 1 1 4 3c-.9.4-1 1-1 2m0 3v.1',
  full:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  expand:'M4 10V4h6M4 4l6 6m10 4v6h-6m6 0-6-6M20 9V5h-4M4 15v4h4',
  power:'M12 2v10M6 5a9 9 0 1 0 12 0',
  stop:'M8 2h8l6 6v8l-6 6H8l-6-6V8ZM9 9h6v6H9Z',
  fleet:'M12 2l10 6-10 6L2 8zM2 12l10 6 10-6M2 16l10 6 10-6',
  play:'M7 4l13 8-13 8z', home:'M3 10l9-8 9 8v11h-6v-8H9v8H3Z', pin:'M19 10c0 5-7 12-7 12S5 15 5 10a7 7 0 1 1 14 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  pause:'M8 5v14M16 5v14',back:'M9 4 3 10l6 6m-5-6h10a6 6 0 0 1 6 6v4',
  map:'M2 5l6-3 8 3 6-3v17l-6 3-8-3-6 3z M8 2v17M16 5v17',
  plus:'M12 5v14M5 12h14',minus:'M5 12h14',x:'M5 5l14 14M19 5 5 19',
  layers:'M12 2 2 8l10 6 10-6zM2 12l10 6 10-6M2 16l10 6 10-6',
  fit:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 1v5M12 18v5M1 12h5M18 12h5M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  video:'M4 5h10q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2ZM16 10l6-4v12l-6-4',
  wave:'M2 12h4l3-9 5 18 3-9h5',down:'M5 6l7 7 7-7m-14 6 7 7 7-7',
  mic:'M9 5a3 3 0 1 1 6 0v7a3 3 0 1 1-6 0ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-3 0h6',
  send:'M2 3l20 9-20 9 3-9ZM5 12h17',
  people:'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 21v-2a6 5 0 0 1 6-5h2a6 5 0 0 1 6 5v2M17 5a4 4 0 0 1 0 7m1 3q4 1 4 6',
  target:'M12 2 2 12l10 10 10-10z M12 7v6m0 3v.1',
  radar:'M22 12a10 10 0 1 1-6-9m1 9a5 5 0 1 1-6-5m1 5 9-9M13 12a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
  hand:'M6 12V6a1.5 1.5 0 0 1 3 0v5-8a1.5 1.5 0 0 1 3 0v8-7a1.5 1.5 0 0 1 3 0v7-5a1.5 1.5 0 0 1 3 0v8l1-2q2-3 4 0l-4 7q-3 4-8 3-4 0-6-5l-3-6q1-3 4 1Z',
  fire:'M12 2Q9 7 10 12L6 8Q1 17 9 21Q6 18 13 12Q18 18 15 21Q26 15 12 2Z',
  block:'M2 8h20v8H2zM5 8l4 8M12 8l4 8M5 16v5m14-5v5',
  signal:'M8 8a6 6 0 0 0 0 8M16 8a6 6 0 0 1 0 8M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  wall:'M3 4h8v7H3zM13 4h8v7h-8zM3 13h8v7H3zM13 13h8v7h-8z',
  follow:'M12 3l7 17-7-4-7 4z',
  marquee:'M3 8V3h5m4 0h3m4 0h2v5m0 4v3M3 12v4m0 3v2h5m3 0h2M14 13l8 3-4 2-1 4z',
  low:'M4 5h6m4 0h6M7 5v3m10-3v3M7 8h10l-2 4H9zM12 15v3m-3-1 3 3 3-3M3 22h18',
  push:'M3 6v12M7 12h9m-4-4 4 4-4 4M20 5v14',
  zoom:'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0M15.500 15.500 21 21M10.500 7.500v6m-3-3h6',
  spin:'M20 12a8 8 0 1 1-2.500-5.800M20 3v5h-5'
};
const icon=name=>'<svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="'+paths[name]+'"/></svg>';
const glyph=id=>'<svg aria-hidden="true" viewBox="0 0 34 24"><path d="'+(id==='uav'?
  'M12 10h10l2 3-2 3H12l-2-3zM14 10 8 5m12 5 6-5M13 16l-6 4m14-4 6 4M2 5h10M22 5h10M3 20h9m10 0h9M5 3h4m16 0h4M16 13h2':
  'M8 9h17l4 5H4zM7 15h20a3.5 3.5 0 0 1 0 7H7a3.5 3.5 0 0 1 0-7M8 18.5h1m7 0h1m7 0h1M14 9V5h7v4M17 5V2m-3 0h6M27 11l4-3')+'"/></svg>';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const text=(id,value)=>{const node=$(id);if(node.textContent!==value)node.textContent=value};
const clock=n=>[Math.floor(n/3600),Math.floor(n/60)%60,Math.floor(n)%60].map(v=>String(v).padStart(2,'0')).join(':');
const byName=id=>NAMES[id]||id||'未分配';
const device=id=>S.devices.find(d=>d.id===id);
const current=()=>device(S.selected);
const target=id=>S.targets.find(t=>t.id===id);
const show=(id,enabled=true)=>$(id).hidden=!enabled;
const palette=p=>p==='高'?'high':p==='中'?'medium':'low';
const fullName=id=>CODES[id]+' · '+byName(id);
const faulted=d=>d&&(d.fault||d.faulted||d.state?.includes('故障')||d.state?.includes('失联'));
const busy=new Set();
let S={devices:[],targets:[],logs:[],ready:false},connected=false,lastReply=0,closing=false;
let voicePending=null,selectionPending=null;
let focusPending=null,approvedId=null,displayedId=null,page='',analysisTab='mission';
const lowPower=d=>Number.isFinite(d?.battery)&&d.battery<15;
const dispatchable=d=>d?.online&&!faulted(d)&&!lowPower(d);
const isPerson=t=>t&&!t.rejected&&['victim','signal'].includes(t.kind);
const activeTarget=()=>isPerson(target(S.focus))?S.focus:'';
const fmt=(n,unit='',digits=0)=>Number.isFinite(n)?n.toFixed(digits)+unit:'—';
const fmtAt=n=>Number.isFinite(n)?clock(n):'—';
const short=n=>Number.isFinite(n)?(n>=3600?clock(n):clock(n).slice(3)):'—';
let placing=null,contextPoint=null,zoomedFeed=null,viewTarget='',onlyPeople=false,isFollowing=true,lastLog='',rowSnapshot='',formFocus=null;
let logFilter='',mainFeed='',feedOwner='',wall=false,known=null,voiceRun=null,booted=false;
const streams=new Map();
const devices=['uav','g1','g2'];
const carTitles={uav:'侦察无人机',g1:'一号搜救车',g2:'二号搜救车',hand:'手势识别'};
const voiceLabels={offline:'语音服务未连接',ready:'点击后说话',starting:'正在打开麦克风',recording:'正在收音 · 再点一次提交',processing:'正在识别语音',busy:'正在询问被困人员',error:'识别失败，可重试'};
const logLabels={task:'任务',system:'系统',alert:'预警',voice:'语音',sensor:'感知'};
const GESTURES=[['张开手掌','全局急停'],['握拳','暂停'],['胜利手势','继续'],['拇指向下','返航'],['拇指向上','查询状态']];
const handHelp='张开手掌可全局急停。对当前设备，握拳暂停，胜利手势继续，拇指向下返航，拇指向上查询状态。';
const semanticMode=()=>S.local_llm?'本地混合':S.hybrid?'云端辅助':'纯规则';
const supportLocked=status=>!['待支援','已回应','未回应','已支援'].includes(status);
function toast(msg,bad=false){
  if(!msg)return;
  const el=document.createElement('div');el.className='toast'+(bad?' bad':'');el.textContent=msg;
  const list=$('toasts');list.append(el);
  while(list.children.length>3)list.firstChild.remove();
  setTimeout(()=>el.remove(),bad?5100:3000);
}
function can(action){
  if(action==='estop')return true;
  if(!connected)return false;
  if(action==='reset')return S.estop&&S.can_reset;
  if(action==='voice')return !voicePending&&!busy.has('voice')&&!S.estop&&(S.voice==='recording'||(!focusPending&&!selectionPending&&['ready','error'].includes(S.voice)));
  if(['start','return','pause','resume','goto','support','prioritize','retake','rally','muster','patrol','clear'].includes(action))return S.ready&&!S.estop;
  return true;
}
async function post(action,fields={}){
  if(action==='estop'){pollAbort?.abort();feedSource?.close();feedSource=null;atlas.pushUntil=0}
  if(!can(action)){
    toast(!connected?'连接已中断，指令未发送':S.estop?'当前处于全局急停':'当前功能尚未就绪',true);
    return false;
  }
  if(busy.has(action)&&action!=='estop')return false;
  const oldVoice=S.voice;
  busy.add(action);if(action==='voice')refreshVoice();
  if(action==='select'){
    selectionPending={id:fields.device,expires:Infinity};
    updateCards();
  }
  const ctrl=new AbortController();
  const timeout=setTimeout(()=>ctrl.abort(),action==='text'?30000:10000);
  try{
    const res=await fetch('/api/cmd',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...fields}),signal:ctrl.signal,cache:'no-store'});
    const ack=await res.json();
    const ok=!!(res.ok&&ack.ok);
    if(action==='estop'&&ok&&ack.locked?.estop){
      pollAbort?.abort();feedSource?.close();feedSource=null;
      S=ack.locked;connected=true;lastReply=Date.now();refresh();
    }
    // Wait for a fresh worker state before accepting another toggle.
    if(ok&&action==='voice')voicePending={oldVoice,expires:Date.now()+1400};
    if(!ok)toast(ack.message||'指令未通过校验',true);
    else if(!['select','focus','voice','report','shutdown'].includes(action)&&ack.message!=='已受理')toast(ack.message);
    if(action==='shutdown'&&ok){
      closing=true;feedSource?.close();closeAll();
      streams.forEach(({img})=>img.removeAttribute('src'));
      show('alarm');text('alarm','本次仿真正在关闭，可以退出此页面。');
    }
    return ok;
  }catch(err){
    toast('未收到操作回执，请核实设备状态后再试',true);return false;
  }finally{
    clearTimeout(timeout);busy.delete(action);
    if(action==='voice')refreshVoice();
    if(action==='select'&&selectionPending){
      selectionPending.expires=Date.now()+1400;
      updateCards();
    }
  }
}
function humanTime(){
  text('backend',connected?S.backend||'仿真已连接':lastReply?'通信中断':'连接仿真中');
  $('backend').title=S.backend||'';
  text('mode',connected?(S.estop?'急停锁定':!S.ready?'等待仿真数据':S.mode||'等待任务'):(lastReply?'等待重新连接':'接入中'));
  $('connection').className='connection '+(connected?(S.ready?'ok':''):lastReply?'offline':'');
  text('elapsed',lastReply?clock(S.elapsed||0):'--:--:--');
  const victims=S.targets.filter(t=>t.kind==='victim'&&!t.rejected);
  tally('total',S.devices.length?victims.length:null);
  tally('verified',S.devices.length?victims.filter(t=>t.confirmed).length:null);
  tally('delivered',S.metrics&&S.devices.length?S.metrics.delivered:null);
  const live=connected?S.devices.filter(d=>d.online).length:0;
  const issues=S.devices.some(d=>lowPower(d)||!d.online||d.state==='受阻');
  text('online',connected?live+'/3 在线'+(issues?' · 处置':''):'等待连接');
  $('health').classList.toggle('ok',live===3&&!issues);
  $('health').classList.toggle('partial',connected&&issues);
  $('health').disabled=!connected;
  const coverage=bound(Number(S.coverage)||0,0,100),split=atlas.split;
  text('coverage',S.map||S.devices.length?coverage.toFixed(1)+'%':'—');
  $('bar').style.width=(split?split.ground:0)+'%';$('barAir').style.width=(split?split.aerial:0)+'%';
  text('partGround',split?split.ground.toFixed(1):'—');text('partAir',split?split.aerial.toFixed(1):'—');
  text('partNone',split?bound(100-split.ground-split.aerial,0,100).toFixed(1):'—');
  document.body.classList.toggle('locked',!!S.estop);
  document.body.classList.toggle('offline',!connected&&lastReply>0);
  show('alarm',S.estop||(!connected&&lastReply>0));show('reset',!!S.estop);
  text('alarm',!connected?'连接中断，画面与状态停留在 '+new Date(lastReply).toLocaleTimeString('zh-CN',{hour12:false}):(S.reason||'全局急停已锁定')+(S.can_reset?'。确认现场安全后，点击右上角「人工复位」':'。正在等待复位条件满足'));
  $('reset').disabled=!can('reset');
}
function tally(id,n){
  const node=$(id),value=Number.isFinite(n)?String(n).padStart(2,'0'):'—';
  if(node.textContent===value)return;
  const grew=node.textContent!=='—'&&Number(value)>Number(node.textContent);
  node.textContent=value;
  if(grew){node.classList.remove('bump');void node.offsetWidth;node.classList.add('bump')}
}
// 启动页只列出真实的接入状态。
function boot(){
  if(booted)return;
  if(connected&&S.devices.length){booted=true;$('boot').classList.add('done');setTimeout(()=>$('boot').remove(),700);return}
  const waiting=S.camera_status||'等待摄像头';
  const steps=[['指挥服务',connected,connected?'已连接':'连接中'],
    ['仿真与传感器',S.ready,S.ready?'已就绪':S.mode||'等待启动'],
    ['本机语音',connected&&S.voice&&S.voice!=='offline',connected&&S.voice&&S.voice!=='offline'?'已就绪':'加载模型'],
    ['手势摄像头',connected&&S.camera,connected&&S.camera?'已连接':waiting]];
  const html=steps.map(([name,ok,note])=>'<li class="'+(ok?'ok':'')+'"><i></i><b>'+name+'</b><span>'+esc(note)+'</span></li>').join('');
  if($('bootSteps').rendered!==html){$('bootSteps').innerHTML=html;$('bootSteps').rendered=html}
  text('bootLog',S.logs?.at(-1)?.text||'首次启动需要装载场景与模型，通常在两分钟内完成');
}
async function setFocus(id){
  if(!connected)return;
  if(focusPending){focusPending.next=id;return}
  if(id===activeTarget())return;
  focusPending={id,expires:Infinity};
  refreshContext();
  const ok=await post('focus',{target:id});
  focusPending.expires=ok?Date.now()+1600:0;
  refreshContext();
}
function refreshContext(){
  if(focusPending&&!busy.has('focus')&&(focusPending.id===activeTarget()||Date.now()>=focusPending.expires)){
    const next=focusPending.next;
    focusPending=null;
    if(next!==undefined)setFocus(next);
  }
  const id=activeTarget();
  show('focusChip',!!id);
  text('focusLabel',id);
  $('focusChip').disabled=!!focusPending||!connected;
  $('focusChip').setAttribute('aria-label','清除关联目标 '+id);
  $('text').placeholder=id?'可输入「让二号车去支援他」':'输入指令，例如「一号车去办公楼」';
}
function refreshApproval(){
  const proposal=S.proposal;
  const id=connected&&!S.estop&&proposal&&proposal.id!==approvedId?proposal.id:null;
  if(id!==displayedId){
    displayedId=id;
    show('approval',id!=null);
    // 任何浮层出现时，全局急停都保持可用。
    for(const el of qa('main, .top nav, #modal'))el.inert=id!=null;
    if(id!=null){
      $('proposalText').innerHTML=esc(proposal.text).replace(/(一号车|二号车|无人机|全体设备|[VHF]\d{2})/g,'<mark>$1</mark>');
      $('fuse').replaceWith(Object.assign(document.createElement('i'),{id:'fuse'}));
      $('decline').focus({preventScroll:true});
    }
  }
  // 确认框已完整显示调度内容，不再重复弹出同一句提示。
  if(id!=null)for(const el of qa('.toast:not(.bad)'))el.remove();
  $('approve').disabled=!S.ready||busy.has('approve');
  $('decline').disabled=busy.has('approve');
}
async function resolveApproval(confirm){
  const id=displayedId;
  if(id==null||id!==S.proposal?.id||busy.has('approve'))return;
  const request=post('approve',{id,confirm});
  refreshApproval();
  if(await request)approvedId=id;
  refreshApproval();
}
function refreshVoice(){
  const status=connected?S.voice||'offline':'offline';
  if(voicePending&&(status!==voicePending.oldVoice||Date.now()>=voicePending.expires))voicePending=null;
  const recording=status==='recording';
  const description=voiceLabels[status]||status;
  const activity=voicePending||busy.has('voice')?(recording?'正在结束输入':'正在打开麦克风'):description;
  text('speechState',(connected?semanticMode()+' · ':'')+activity);
  $('speechState').title=$('speechState').textContent;
  $('voice').className=recording?'recording':['starting','processing'].includes(status)?'working':'';
  $('voice').disabled=!can('voice');$('voice').title=description;
  const label=recording?'停止输入':'语音输入';
  if($('voice').lastChild.textContent!==label)$('voice').innerHTML=icon(recording?'stop':'mic')+'<span>'+label+'</span>';
  voiceStage(status);
}
const lastLogKey=()=>JSON.stringify(S.logs?.at(-1)||0);
// 收音、识别、执行三步都取自语音服务的真实阶段。波纹只表示状态，不代表音量。
function voiceStage(status){
  const talking=['starting','recording','processing'].includes(status);
  if(talking&&!voiceRun?.open)voiceRun={open:true,mark:lastLogKey(),since:0,until:0,heard:''};
  if(voiceRun?.open){
    if(status==='recording'&&!voiceRun.since)voiceRun.since=Date.now();
    if(!talking){
      const logs=S.logs||[],from=logs.findLastIndex(r=>JSON.stringify(r)===voiceRun.mark)+1;
      const heard=logs.slice(from).findLast(r=>r.text.startsWith('语音识别 · '));
      voiceRun={open:false,heard:heard?heard.text.slice(7):'',until:heard?Date.now()+3200:0};
    }
  }
  const echo=voiceRun&&!voiceRun.open&&Date.now()<voiceRun.until,asking=status==='busy'&&connected;
  const on=talking||echo||asking,stage=$('voiceStage');
  show('voiceStage',on);
  if(!on)return;
  stage.className=asking?'asking':echo?'echo':status;
  const asked=S.devices.find(d=>d.state==='询问');
  text('stageText',asking?(asked?byName(asked.id)+'正在询问 '+asked.target:'正在询问被困人员'):echo?'“'+voiceRun.heard+'”':status==='starting'?'正在打开麦克风':status==='recording'?'请讲，说完点“停止输入”':'正在识别');
  text('stageTime',status==='recording'&&voiceRun.since?Math.floor((Date.now()-voiceRun.since)/1000)+' / 30 秒':'');
  show('stageSteps',!asking);
  const at=echo?2:status==='processing'?1:0;
  qa('#stageSteps li').forEach((li,i)=>li.className=i<at?'past':i===at?'now':'');
}
function makeCards(){
  for(const id of devices){
    const unit=document.createElement('div');unit.className='unit';unit.id='unit-'+id;
    unit.style.setProperty('--c',TEAM[id]);unit.style.setProperty('--b',BRIGHT[id]);
    unit.innerHTML='<button class="machine" id="machine-'+id+'"><span class="who"><b>'+carTitles[id]+'</b><i>'+CODES[id]+'</i></span><span class="flag"></span>'+
      '<span class="product"><img src="/'+id+'.png" alt="" draggable="false"></span>'+
      '<span class="task"></span>'+
      '<span class="readouts"><span><small>速度</small><b class="speed"></b><em>m/s</em></span><span><small>'+(id==='uav'?'高度':'剩余路程')+'</small><b class="extra"></b><em>m</em></span><span><small>航向</small><b class="course"></b><em>°</em></span></span>'+
      '<span class="gauge" title="刻度线为 15%，低于此值不再接受派单"><span class="cells"><i></i></span><b class="pct"></b></span></button><div class="slot"></div>';
    unit.querySelector('img').onerror=()=>{unit.querySelector('.product').innerHTML=glyph(id)};
    unit.firstChild.onclick=()=>{cancelPlace();post('select',{device:id})};
    unit.firstChild.ondblclick=()=>lookAt(id);
    $('devices').append(unit);
  }
}
const remaining=d=>(d.path||[]).reduce((sum,p,i,all)=>sum+Math.hypot(p[0]-(i?all[i-1][0]:d.x),p[1]-(i?all[i-1][1]:d.y)),0);
function updateCards(){
  if(selectionPending&&(S.selected===selectionPending.id||Date.now()>=selectionPending.expires))selectionPending=null;
  const chosen=selectionPending?.id||S.selected||'g1';
  for(const id of devices){
    const unit=$('unit-'+id),card=$('machine-'+id),d=device(id);
    const active=chosen===id;
    unit.classList.toggle('selected',active);unit.classList.toggle('off',!d?.online||!connected);
    unit.classList.toggle('lost',!!d&&lastReply>0);
    unit.classList.toggle('faulted',!!faulted(d)||!!S.estop);
    unit.classList.toggle('moving',connected&&!!d?.online&&d.speed>0);
    if(active&&$('control').parentNode!==unit.lastChild)unit.lastChild.append($('control'));
    card.setAttribute('aria-pressed',String(active));card.disabled=!connected||!d||!!selectionPending;
    const write=(s,v)=>{const t=unit.querySelector(s);if(t.textContent!==v)t.textContent=v};
    const pct=Math.round(bound(d?.battery||0,0,100));
    write('.pct',d?pct+'%':'—');
    unit.querySelector('.gauge').className='gauge '+(pct>35?'':pct>=15?'low':'critical');
    unit.querySelector('.cells i').style.width=pct+'%';
    write('.flag',!connected?'未连接':faulted(d)?'故障':d?.online?d.state||'在线':d?'离线':'等待');
    write('.task',d?.task||'等待指令');
    write('.speed',d?Number(d.speed||0).toFixed(1):'—');
    write('.extra',!d?'—':id==='uav'?Number(d.z||0).toFixed(1):d.path?.length?remaining(d).toFixed(1):'—');
    write('.course',d?String(Math.round(((90-(d.yaw||0)*180/Math.PI)%360+360)%360)%360).padStart(3,'0'):'—');
    card.title=d?[fullName(id),d.task,fmtPoint(d.x,d.y),Number.isFinite(d.distance)?'累计行驶 '+d.distance.toFixed(0)+' m':''].filter(Boolean).join(' · '):carTitles[id];
  }
  const d=current();
  text('focusTitle',selectionPending?'正在切换设备':d?'调度'+byName(d.id):'设备调度');
  text('fault',faulted(d)?'恢复设备':'模拟故障');
  for(const el of qa('[data-action]')){
    const item=el.dataset;
    el.disabled=!can(item.action)||(!item.device&&item.action!=='prioritize'&&(!!selectionPending||!d?.online||faulted(d)));
  }
  $('gotoPoint').disabled=$('zoneSend').disabled=!can('goto')||!!selectionPending||!dispatchable(d);
  $('zoneSend').title=lowPower(d)?'电量低于 15%，请先返航充电':'前往所选区域';
  $('fault').disabled=!connected||!d||!!selectionPending;
  $('send').disabled=!connected||busy.has('text')||!!focusPending||!!selectionPending;
  for(const b of qa('#orders button'))b.disabled=!can('rally')||b.dataset.order==='patrol'&&!dispatchable(device('uav'));
  $('add').disabled=$('report').disabled=$('overview').disabled=!connected;
}
// 把后端日志整理成对话。操作员指令和被困人员的回应单独成行，其余保持原文。
function speaker(row){
  const said=row.text.match(/^(语音识别|文字指令) · ([\s\S]*)$/);
  if(said)return {who:'指挥员',cls:'op',body:said[2],note:said[1]==='语音识别'?'语音':'文字',talk:true};
  const reply=row.text.match(/^(V\d+) · ([\s\S]*)$/);
  // “未取得回应”是系统的判断，不能显示成被困人员说的话。
  if(reply&&/^本轮未取得/.test(reply[2]))return {who:'询问',cls:'voice',body:row.text,talk:true};
  if(reply&&['voice','alert'].includes(row.kind))return {who:reply[1],cls:'victim',body:reply[2],talk:true,ref:reply[1]};
  if(row.text.startsWith('手势 · '))return {who:'手势',cls:'op',body:row.text.slice(5),talk:true};
  return {who:logLabels[row.kind]||'系统',cls:esc(row.kind),body:row.text,talk:row.kind==='voice'};
}
function updateLogs(){
  const logs=S.logs||[];
  const key=logFilter+JSON.stringify(logs)+S.targets.length;
  if(lastLog===key)return;
  const before=lastLog;lastLog=key;
  const box=$('logView'),lastScroll=box.scrollTop;
  const lines=logs.map(row=>[row,speaker(row)]).filter(([row,s])=>!logFilter||(logFilter==='talk'?s.talk:logFilter==='task'?['task','sensor'].includes(row.kind)&&!s.talk:row.kind==='alert')).map(([row,s])=>
    '<div class="entry '+s.cls+'"><time>'+esc(row.time)+'</time><span class="kind">'+(s.ref&&target(s.ref)?'<a data-ref="'+esc(s.ref)+'">'+esc(s.who)+'</a>':esc(s.who))+'</span><p>'+esc(s.body).replace(/([VHF]\d{2})(?!\d)/g,(m,id)=>target(id)?'<a data-ref="'+id+'">'+id+'</a>':m)+(s.note?'<small>'+s.note+'</small>':'')+'</p></div>');
  box.innerHTML=lines.join('')||'<div class="quiet">'+(logFilter?'暂无此类消息':'任务、语音和感知消息会按时间显示在这里')+'</div>';
  if(before&&isFollowing)box.lastElementChild?.classList.add('new');
  box.scrollTop=isFollowing?box.scrollHeight:lastScroll;
}
const STEPS=[['found','发现'],['answered','询问'],['delivered','送达'],['confirmed','核查']];
const reached=(t,k)=>k==='found'||(k==='confirmed'?t.confirmed:Number.isFinite(t.times?.[k])||(k==='delivered'&&t.status==='已支援'));
function updateLedger(){
  const entries=S.targets.filter(t=>!onlyPeople||t.kind==='victim'||t.kind==='signal');
  const key=JSON.stringify([onlyPeople,viewTarget,activeTarget(),entries.map(t=>[t.id,t.kind,t.clue,t.assigned,device(t.assigned)?.state,t.support,t.confirmed,t.priority,t.status,t.rejected,t.retake,t.times])]);
  if(rowSnapshot===key)return;
  rowSnapshot=key;
  text('filter',onlyPeople?'仅看人员':'全部目标');
  $('filter').classList.toggle('active',onlyPeople);
  show('empty',!entries.length);
  const had=document.activeElement?.dataset?.tid;
  $('rows').innerHTML=entries.map(t=>{
    const risk=isRisk(t);
    const msg=t.rejected?'已驳回，可在详情中重新开启核查':t.retake?'已申请近距重拍':t.clue||(risk?KINDS[t.kind]+'，已划入风险区':t.status==='核查中'?byName(t.assigned)+(device(t.assigned)?.state==='暂停'?'已暂停':'正在前往'):t.status==='询问中'?'设备已停稳，正在询问':'等待设备靠近核查');
    const tone=risk?'risk':t.confirmed?'ok':t.kind==='signal'?'signal':'';
    const status=['未回应','受阻','待支援','待复核'].includes(t.status)?'pending':['已支援','已回应','已移开'].includes(t.status)?'done':t.status==='清障中'?'work':risk?'':'work';
    const state=t.rejected?'已驳回':t.retake?'待重拍':t.status;
    const crew=[...new Set([t.assigned,t.support].filter(i=>TEAM[i]))].map(i=>'<i class="crew" style="background:'+TEAM[i]+'" title="'+byName(i)+'"></i>').join('');
    const track=risk?'':'<span class="steps" aria-label="处置进度">'+STEPS.map(([k,name])=>'<i class="'+(reached(t,k)?'on':'')+'" title="'+name+(Number.isFinite(t.times?.[k])?' '+fmtAt(t.times[k]):reached(t,k)?'':'，未完成')+'"></i>').join('')+'</span>';
    return '<div class="row '+(t.rejected?'rejected ':'')+((viewTarget||activeTarget())===t.id?'selected':'')+'" role="listitem" tabindex="0" data-tid="'+esc(t.id)+'" title="'+esc(msg)+'">'+
      '<span class="badge '+tone+'">'+icon(risk?(t.kind==='fire'?'fire':t.kind==='block'?'block':'target'):t.kind==='signal'?'signal':t.confirmed?'check':'people')+'</span>'+
      '<span class="line"><b>'+esc(t.id)+'</b><span class="level '+palette(t.priority)+'">'+esc(t.priority||'—')+'</span><span class="state '+status+'">'+esc(state)+'</span>'+crew+'</span>'+track+
      '<span class="clue">'+esc(msg)+'</span></div>';
  }).join('');
  if(had)$('rows').querySelector('[data-tid="'+had+'"]')?.focus({preventScroll:true});
}
function makeCameras(){
  for(const id of [...devices,'hand']){
    const view=document.createElement('div');view.className='feed '+id;view.tabIndex=0;
    view.setAttribute('role','button');
    view.style.setProperty('--c',TEAM[id]);
    view.innerHTML='<div class="standby">'+icon(id==='hand'?'hand':'video')+'<span>等候画面</span></div><canvas aria-hidden="true" width="40" height="30"></canvas><img alt="" draggable="false">'+
      '<div class="feedTag"><i></i><b>'+carTitles[id]+'</b><b class="brief">'+(id==='hand'?'手势':byName(id))+'</b>'+(id==='hand'?'':'<small>'+CODES[id]+'</small>')+'</div><div class="feedLive">'+icon('expand')+'</div><div class="feedData"></div>'+
      (id==='hand'?'<div class="handState" id="gesture">等候手势</div><ul class="handHelp">'+GESTURES.map(([a,b])=>'<li data-g="'+a+'"><b>'+a+'</b><span>'+b+'</span></li>').join('')+'</ul>':'');
    if(id==='hand')view.title=handHelp;
    view.onclick=()=>{
      if(zoomedFeed){closeAll();return}
      if(wall){setWall(false);pickFeed(id);return}
      if(mainFeed!==id){pickFeed(id);return}
      closeAll();zoomedFeed=view;view.classList.add('max');show('veil');
    };
    view.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();view.click()}};
    const img=view.querySelector('img');
    const item={view,img,available:false,waiting:false,startedAt:0,next:0,matte:view.querySelector('canvas').getContext('2d')};
    img.onload=()=>{
      if(!item.available||!img.hasAttribute('src')||!img.naturalWidth)return;
      view.classList.add('streaming');item.waiting=false;
    };
    img.onerror=()=>{
      if(!item.available||!img.hasAttribute('src'))return;
      view.classList.remove('streaming');item.next=Date.now()+3500;item.waiting=false;
    };
    streams.set(id,item);$('cameras').append(view);
  }
}
function pickFeed(id){
  mainFeed=id;
  streams.forEach(({view},k)=>{
    view.classList.toggle('primary',k===id);
    view.setAttribute('aria-label',(k===id?'放大':'切换到')+carTitles[k]+'画面');
  });
}
function setWall(on){
  if(on)closeAll();
  wall=on;$('cameras').classList.toggle('wall',on);
  document.body.classList.toggle('walled',on);
  $('wall').setAttribute('aria-pressed',String(on));
  $('wall').querySelector('span').textContent=on?'退出监控墙':'监控墙';
}
function updateCameras(){
  const now=Date.now();
  // 切换调度设备时，主画面跟着切换。手动选定的画面保留到下次切换设备。
  if(S.selected&&feedOwner!==S.selected){feedOwner=S.selected;pickFeed(S.selected)}
  streams.forEach((item,id)=>{
    const {view,img}=item,d=device(id);
    view.classList.toggle('selected',S.selected===id);
    view.classList.toggle('asking',connected&&d?.state==='询问');
    const available=connected&&(id!=='hand'||!!S.camera);
    if(available&&!item.available)item.next=0;
    item.available=available;view.classList.toggle('linked',available);
    const placeholder=view.querySelector('.standby span');
    const note=!connected?'等待连接':id==='hand'&&!S.camera?(S.camera_status||'摄像头未就绪'):'等待视频流';
    if(placeholder.textContent!==note)placeholder.textContent=placeholder.title=note;
    const data=view.querySelector('.feedData');
    const line=!d||!connected?'':d.state==='询问'?'正在询问 '+d.target:id==='uav'?'高度 '+Number(d.z||0).toFixed(1)+' m　速度 '+Number(d.speed||0).toFixed(1)+' m/s':(d.target?'目标 '+d.target+'　':d.zone+' 区　')+'速度 '+Number(d.speed||0).toFixed(1)+' m/s';
    if(data.textContent!==line)data.textContent=line;
    if(!available){
      if(img.hasAttribute('src'))img.removeAttribute('src');
      item.matte.clearRect(0,0,40,30);
      view.classList.remove('streaming');item.waiting=false;
      return;
    }
    if(item.waiting&&img.naturalWidth){
      view.classList.add('streaming');item.waiting=false;
    }
    // 用缩小的当前帧作模糊衬底，补足留白，不裁切原画面。
    if(img.naturalWidth&&!$('cameras').classList.contains('fill')){
      try{ item.matte.drawImage(img,0,0,40,30) }catch{ /* 视频流正在切换 */ }
    }
    // MJPEG 响应可能一直保持打开却没有首帧。
    if(item.waiting&&(id==='hand'||S.ready)&&now-item.startedAt>=3000)item.waiting=false;
    if(!item.waiting&&!view.classList.contains('streaming')&&now>=item.next){
      item.waiting=true;
      img.src='/cam/'+id+(item.startedAt?'?retry='+now:'');
      item.startedAt=now;
    }
  });
  const gesture=connected&&S.camera?(S.gesture||'未检测到手势'):'未连接';
  text('gesture',gesture);
  $('gesture').title=gesture;
  $('gesture').classList.toggle('found',GESTURES.some(([a])=>gesture.startsWith(a)));
  qa('.handHelp li').forEach(li=>li.classList.toggle('on',gesture.startsWith(li.dataset.g)));
}
// 新目标与紧急求助在地图上弹出提示，依据是两次状态之间的真实差异。
function watchTargets(){
  if(!connected||!S.devices.length)return;
  const next=new Map(S.targets.map(t=>[t.id,t.kind+'|'+(t.status==='待支援'||t.status==='支援中')]));
  if(known)for(const t of S.targets){
    const was=known.get(t.id);
    if(t.rejected)continue;
    if(!was)callout(t,t.kind==='signal'?'收到求救信号':(t.source&&t.source!=='演练注入'?t.source+'发现':'新增')+KINDS[t.kind]);
    else if(was.startsWith('signal')&&t.kind==='victim')callout(t,(t.source||'设备')+'核实了求救信号');
    else if(was.endsWith('false')&&next.get(t.id).endsWith('true'))callout(t,'需要支援',true);
  }
  known=next;
}
function callout(t,title,urgent=false){
  const el=document.createElement('button');el.className='callout'+(urgent||t.kind==='fire'?' urgent':'');
  el.innerHTML='<span class="badge '+(isRisk(t)?'risk':t.kind==='signal'?'signal':'')+'">'+icon(isRisk(t)?'target':t.kind==='signal'?'signal':'people')+'</span><span><b>'+esc(t.id)+'　'+esc(title)+'</b><small>'+esc(urgent?t.clue:fmtPoint(t.x,t.y))+'</small></span>'+icon('next');
  el.onclick=()=>{el.remove();details(t.id)};
  $('callouts').append(el);
  while($('callouts').children.length>2)$('callouts').firstChild.remove();
  setTimeout(()=>{el.classList.add('leave');setTimeout(()=>el.remove(),260)},urgent?9000:6000);
  atlas.ping(t.id);
}
function refresh(){
  atlas.busy=S.metrics?.cpu>90;
  atlas.setState(S,connected);
  boot();humanTime();refreshContext();refreshVoice();updateCards();watchTargets();updateLogs();updateLedger();updateCameras();
  if(viewTarget)updateDetails();
  if(order){if(!connected||S.estop)closeOrder();else updateOrder()}
  if(page==='analysis')updateAnalysis();
  if(page==='health')updateHealth();
  refreshApproval();
  if(placing?.device&&S.selected!==placing.device)cancelPlace();
  if(atlas.follow&&atlas.follow!==S.selected)atlas.setFollow(S.selected);
}
// Position samples are strictly presentational. Polls remain authoritative for heartbeats,
 // permissions and command targets. Never let a slow video wall queue an emergency stop.
let feedSource=null,pollAbort=null;
function startPositions(){
  if(!window.EventSource||closing||feedSource||S.estop||busy.has('estop'))return;
  const source=feedSource=new EventSource('/api/stream');
  source.onmessage=event=>{
    if(!connected||!S.ready||S.estop||closing||source!==feedSource)return;
    try{atlas.pushPoses(JSON.parse(event.data))}catch{atlas.pushUntil=0}
  };
  source.onerror=()=>{atlas.pushUntil=0};
}
async function poll(){
  if(closing)return;
  const start=performance.now();
  try{
    const ctrl=pollAbort=new AbortController();
    const timer=setTimeout(()=>ctrl.abort(),2500);
    let res;
    try{res=await fetch('/api/state',{cache:'no-store',signal:ctrl.signal})}
    finally{clearTimeout(timer)}
    if(!res.ok)throw Error('state '+res.status);
    const packet=await res.json();
    if(ctrl.signal.aborted)return;
    if(!Array.isArray(packet.devices)||!Array.isArray(packet.targets))throw Error('bad packet');
    S=packet;connected=true;lastReply=Date.now();startPositions();
  }catch(err){
    if(Date.now()-lastReply>2500)connected=false;
  }finally{
    if(!closing)setTimeout(poll,Math.max(80,400-(performance.now()-start)));
  }
  if(!closing)refresh();
}
function cancelPlace(){placing=null;show('placeBar',false);$('atlas').classList.remove('placing')}
function dropClose(){show('layerBox',false);show('injectBox',false);if(order)closeOrder()}
function closeAll(){
  page='';$('modal').className='';document.body.classList.remove('drawer');
  dropClose();show('modal',false);show('veil',false);show('mapTip',false);
  if(wall)setWall(false);
  if(zoomedFeed){zoomedFeed.classList.remove('max');zoomedFeed=null}
  if(viewTarget){
    viewTarget='';atlas.viewing='';atlas.draw();updateLedger();
  }
  // 详情里弹出的确认框也会经过这里，等它们都关掉再移动镜头。
  setTimeout(()=>{if(!viewTarget&&$('modal').hidden)atlas.leave()},80);
  if(formFocus&&formFocus.isConnected)formFocus.focus({preventScroll:true});
  formFocus=null;
}
function modal(title,html,buttons){
  closeAll();cancelPlace();
  $('toasts').replaceChildren();
  formFocus=document.activeElement;
  text('modalTitle',title);$('body').innerHTML=html;
  $('body').scrollTop=0;
  $('buttons').replaceChildren();
  for(const [label,theme,fn] of buttons){
    const btn=document.createElement('button');btn.type='button';btn.textContent=label;btn.className=theme;
    btn.onclick=async()=>{
      if(!fn){closeAll();return}
      btn.disabled=true;
      try{
        const result=await fn();
        if(result!==false&&btn.isConnected)closeAll();
      }finally{btn.disabled=false}
    };
    $('buttons').append(btn);
  }
  show('veil');show('modal');$('modal').querySelector('[data-close]').focus({preventScroll:true});
}
const cancelBtn=['取消',''];
function confirmAction(title,message,action,fields,style='warn'){
  modal(title,'<p>'+esc(message)+'</p>',[cancelBtn,['确认'+title,style,()=>post(action,fields)]]);
}
function selectDevice(id,options=devices){
  return '<select id="dispatchTo" aria-label="调度设备">'+options.map(i=>
    '<option value="'+i+'" '+(id===i?'selected':'')+' '+(dispatchable(device(i))?'':'disabled')+'>'+fullName(i)+(lowPower(device(i))?' · 低电量':'')+'</option>').join('')+'</select>';
}
function supportDialog(id){
  const t=target(id);
  const eligible=devices.filter(i=>i!=='uav'&&i!==t?.assigned&&dispatchable(device(i))&&!['暂停','询问','留守','支援','取物资','重拍','清障'].includes(device(i).state));
  if(!isPerson(t)||t.kind!=='victim'||supportLocked(t.status)||!eligible.length){toast('需要另一辆可调度的地面车，请先检查设备与任务状态。',true);return false}
  const deviceId=eligible.includes($('dispatchTo').value)?$('dispatchTo').value:eligible[0];
  modal('派车支援 '+id,'<p>支援车将停止当前任务，返回基地领取物资，再前往目标附近。</p><label>可用支援车'+selectDevice(deviceId,eligible)+'</label>',
    [['返回','',()=>{details(id);return false}],['确认支援','solid',()=>post('support',{device:$('dispatchTo').value,target:id})]]);
  return false;
}
function swapHTML(id,html){
  const el=$(id);
  // Retain loaded evidence, active controls and scroll during the 400 ms state polls.
  if(el.rendered!==html){el.innerHTML=html;el.rendered=html}
}
function decisionCard(d){
  if(!d)return '<div class="noData">尚未生成调度记录</div>';
  const rows=d.candidates||[],worst=Math.max(1,...rows.map(c=>c.score).filter(Number.isFinite));
  const candidates=rows.map(c=>
    '<div class="candidate '+(c.device===d.chosen?'chosenRoute':'')+'"><b><i style="background:'+TEAM[c.device]+'"></i>'+esc(byName(c.device))+'</b>'+
    '<span class="score"><i style="width:'+(Number.isFinite(c.score)?Math.max(3,c.score*100/worst):0)+'%"></i></span><b class="cost">'+fmt(c.score,'',1)+'</b>'+
    '<small>'+(Number.isFinite(c.distance)?'路径 '+fmt(c.distance,' m',1)+'，':'')+'电量 '+fmt(c.battery,'%')+'。'+esc(c.reason||'—')+'</small></div>').join('');
  return '<article class="decision"><div class="decisionTitle"><b>'+esc(d.target||'本次调度')+' 派'+esc(byName(d.chosen))+esc(d.role)+'</b><time>'+fmtAt(d.at)+'</time></div>'+
    '<p>'+esc(d.reason||'未记录说明')+(Number.isFinite(d.eta)?'，派单时预计 '+fmt(d.eta,' 秒',1):'')+'</p>'+
    (candidates?'<div class="candidates"><div class="candidate headings"><span>候选设备</span><span>综合代价，越低越优先</span></div>'+candidates+'</div>':'')+'</article>';
}
function photo(key,label,entry){
  const ok=entry&&/^[A-Za-z0-9_-]+\.jpg$/i.test(entry.file);
  const detail=ok?esc(byName(entry.device))+' · '+fmtAt(entry.at):key==='first'?'尚无识别画面':'等待地面车复核';
  const src=ok?'<img src="/evidence/'+entry.file+'" alt="'+label+'证据">'+icon('expand'):icon('video');
  return '<button type="button" class="evidence" data-photo="'+key+'" aria-expanded="false" '+(ok?'title="点击放大或收起"':'disabled')+'><span class="picture">'+src+'</span><span class="caption"><b>'+label+'</b><span>'+detail+'</span></span></button>';
}
function review(action,id){
  const prompts={
    confirm:['确认人员','已核对 '+id+' 的图像证据与位置信息，标记为已人工核查？','solid'],
    reject:['驳回误报','将 '+id+' 标为误报，停止对该目标的调度。记录保留在台账中，可重新开启。','warn'],
    reopen:['重新核查','将 '+id+' 恢复为待复核，请重新指定核查设备。','solid'],
    retake:['重新拍摄','调派可用的地面车前往 '+id+'，获取新的近距图像。','solid']
  };
  const [title,message,style]=prompts[action];
  modal(title,'<p>'+esc(message)+'</p>',[['返回','',()=>{details(id);return false}],['确认'+(action==='confirm'?'核查':title),style,()=>post(action,{target:id})]]);
}
const TIMELINE=[['found','发现'],['verified','到场'],['answered','回应'],['delivered','送达'],['confirmed','核查']];
function updateDetails(){
  const t=target(viewTarget);
  if(!t){closeAll();return}
  const victim=t.kind==='victim',signal=t.kind==='signal',person=victim||signal;
  const loc=t.loc;
  const attrs=[['地图坐标',fmtPoint(t.x,t.y)],['发现来源',t.source||'—']];
  if(person)attrs.push(['负责设备',byName(t.assigned)],['支援设备',byName(t.support)]);
  if(loc){
    const method=loc.method==='projection'?'俯视投影':loc.method;
    attrs.push(['视觉估计',fmtPoint(loc.x,loc.y)],['有效帧数',fmt(loc.n)],['定位方式',method||'—'],['融合后误差',fmt(loc.error,' m',3)]);
  }
  if(t.still)attrs.push(['低空观察',fmt(t.still.seconds,' 秒',1)+'无位移'],['观察期漂移',fmt(t.still.drift,' m',2)]);
  if(t.cleared)attrs.push(['作业车辆',byName(t.cleared.device)],['推移距离',fmt(t.cleared.moved,' m',2)]);
  const state=t.rejected?'已驳回':t.retake?'重拍中':t.status;
  const reviewState=t.rejected?'记录保留':signal?'待视觉识别':victim?t.confirmed?'已人工确认':'待人工核查':'风险点';
  text('modalTitle',t.id+' '+(KINDS[t.kind]||t.kind));
  swapHTML('targetState','<span class="level '+palette(t.priority)+'">'+esc(t.priority)+'优先级</span><b>'+esc(state)+'</b><span>'+reviewState+'</span>');
  swapHTML('targetTimeline',person?TIMELINE.map(([k,name])=>'<li class="'+(reached(t,k)&&(k!=='verified'||Number.isFinite(t.times?.verified))?'on':'')+'"><i></i><b>'+name+'</b><time>'+short(t.times?.[k])+'</time></li>').join(''):'');
  show('targetTimeline',person);
  text('targetClue',t.clue||'暂无反馈');
  text('locNote',signal?'虚线圆表示模拟搜索范围，半径 0.95 m。':loc?.source?'坐标来源 · '+loc.source:'');
  text('contextNote',isPerson(t)&&t.id===activeTarget()?'已关联到对话，可直接说“支援他”':'');
  swapHTML('details',attrs.map(([a,b])=>'<div><dt>'+esc(a)+'</dt><dd>'+esc(b)+'</dd></div>').join(''));
  show('photos',person||!!t.evidence?.first);
  swapHTML('photos',photo('first','首次发现',t.evidence?.first)+(person?photo('close','近距复核',t.evidence?.close):''));
  swapHTML('recentDecision',person?(!t.rejected&&t.blocked_reason?'<p class="blocked">'+esc(t.blocked_reason)+'</p>':'')+decisionCard(t.dispatch):'');
  show('targetRoute',!t.rejected);
  for(const opt of $('dispatchTo').options){
    const d=device(opt.value);
    opt.disabled=!dispatchable(d);
    opt.textContent=fullName(opt.value)+(!d?.online?' · 离线':lowPower(d)?' · 低电量':'');
  }
  const evidence=qa('#photos img').some(img=>img.complete&&img.naturalWidth);
  for(const btn of qa('#buttons button')){
    const action=btn.dataset.review;
    let disabled=!can(action)||busy.has(action),title='';
    btn.hidden=t.rejected?action!=='reopen':action==='reopen'||(action==='clear')!==(t.kind==='block')&&(action==='clear'||action!=='goto'&&!person)||(!person&&!['goto','clear'].includes(action))||(signal&&!['goto','reject'].includes(action));
    if(action==='clear'){disabled||=t.status==='清障中';title=disabled?'正在清障':'地面车用推板把障碍推离道路。也可以在地图上直接拖动它'}
    if(action==='support'){
      disabled||=supportLocked(t.status)||t.retake;
      title=t.status==='支援中'?'已有支援车在执行任务':supportLocked(t.status)?'请等待完成现场核查和询问':'选择另一辆地面车运送物资';
    }
    if(action==='confirm'){
      disabled||=t.confirmed||!evidence||t.retake;
      title=t.confirmed?'已完成核查':t.retake?'等待重拍完成':!evidence?'等待图像证据加载':'核实图像后确认';
    }
    if(action==='retake'){
      disabled||=!evidence||t.retake||['询问中','核查中','待支援','支援中'].includes(t.status);
      title=!evidence?'等待现有图像证据':disabled?'请等待当前任务完成':'请求地面车近距拍摄';
    }
    if(action==='goto'){
      const ground=$('dispatchTo').value!=='uav';
      disabled||=!dispatchable(device($('dispatchTo').value))||(person&&ground&&(t.retake||['询问中','待支援','支援中'].includes(t.status)));
      if(disabled)title='请核对所选设备和当前任务状态';
    }
    btn.disabled=!!disabled;btn.title=title;
  }
}
function details(id){
  const t=target(id);if(!t)return;
  const actions=[['reject','驳回误报','plain'],['reopen','重新核查','solid'],['retake','重新拍摄',''],['support','派车支援',''],['goto','前往目标',''],['clear','推开障碍','solid'],['confirm','确认人员','solid']];
  const buttons=actions.map(([a,label,theme])=>[label,theme,()=>{
    if(a==='support')return supportDialog(id);
    if(a==='goto')return post('goto',{device:$('dispatchTo').value,target:id});
    if(a==='clear')return post('clear',{target:id});
    review(a,id);return false;
  }]);
  modal('目标 '+id,
    '<div class="targetHeader"><div id="targetState"></div></div><ol id="targetTimeline"></ol>'+
    '<div id="photos" class="photos"></div>'+
    '<div class="feedback"><b>线索与反馈</b><p id="targetClue"></p><small id="contextNote"></small></div>'+
    '<dl class="details" id="details"></dl><p id="locNote"></p>'+
    '<div id="recentDecision"></div><label id="targetRoute">前往目标的设备'+selectDevice(S.selected)+'</label>',buttons);
  // 详情以侧栏打开，地图保持可见并把目标移到视野中央。
  $('modal').className='targetDetail';document.body.classList.add('drawer');show('veil',false);
  qa('#buttons button').forEach((btn,i)=>btn.dataset.review=actions[i][0]);
  $('photos').onclick=e=>{
    const btn=e.target.closest('.evidence');
    if(!btn||btn.disabled)return;
    const expand=btn.getAttribute('aria-expanded')!=='true';
    btn.setAttribute('aria-expanded',String(expand));
    if(expand)btn.scrollIntoView({block:'nearest'});
  };
  $('photos').addEventListener('error',e=>{
    if(e.target.tagName!=='IMG')return;
    const btn=e.target.closest('.evidence');
    btn.disabled=true;btn.querySelector('.picture').textContent='证据暂不可用';
  },true);
  viewTarget=id;atlas.viewing=id;atlas.lockAt=performance.now();updateLedger();updateDetails();
  if(!atlas.follow&&Number.isFinite(t.x))atlas.visit(t.x,t.y,Math.max(1.7,atlas.zoom));
  setFocus(isPerson(t)?id:'');
  $('dispatchTo').onchange=updateDetails;
}
function faultDialog(id){
  const d=device(id);if(!d)return;
  if(faulted(d))confirmAction('恢复设备','让'+byName(id)+'重新加入可用设备。','restore',{device:id},'solid');
  else confirmAction('模拟故障','让'+byName(id)+'进入故障状态，可能打断当前任务。','fault',{device:id});
}
function health(){
  modal('设备状态与异常处置','<div id="healthList"></div><small>电量低于 15% 时暂停新派单。恢复故障设备后，请核对当前任务。</small>',[['关闭','']]);
  page='health';
  $('healthList').onclick=async e=>{
    const btn=e.target.closest('[data-resolve]');
    if(!btn||btn.disabled)return;
    const id=btn.dataset.device,action=btn.dataset.resolve;
    if(action==='restore')return faultDialog(id);
    if(action==='inspect')return details(id);
    if(action==='return')return confirmAction('返航',byName(id)+'将结束当前任务，返回基地。','return',{device:id});
    if(await post('select',{device:id}))closeAll();
  };
  updateHealth();
}
function updateHealth(){
  const action=(a,id,label,allowed)=>'<button data-resolve="'+a+'" data-device="'+esc(id)+'" '+(allowed?'':'disabled')+'>'+label+'</button>';
  const cards=S.devices.map(d=>{
    const fault=faulted(d),issue=fault||!d.online||lowPower(d)||d.state==='受阻';
    const route=fault?action('restore',d.id,'恢复设备',can('restore')):lowPower(d)||d.state==='受阻'?action('return',d.id,'返航',d.online&&can('return')):action('select',d.id,'选中调度',d.online&&can('select'));
    return '<div class="healthRow '+(issue?'attention':'')+'"><img src="/'+d.id+'.png" alt=""><div><b>'+esc(carTitles[d.id])+'</b><span>'+esc(d.state)+'，电量 '+fmt(d.battery,'%')+'</span><p>'+esc(d.task)+'</p></div>'+route+'</div>';
  });
  for(const t of S.targets.filter(t=>isPerson(t)&&['受阻','待复核','待支援'].includes(t.status))){
    cards.push('<div class="healthRow attention"><span class="badge">'+icon('people')+'</span><div><b>'+esc(t.id)+'</b><span>'+esc(t.status)+'</span><p>'+esc(t.clue)+'</p></div>'+action('inspect',t.id,'查看与改派',true)+'</div>');
  }
  swapHTML('healthList',cards.join(''));
}
const facts=(items,style='')=>'<div class="facts '+style+'">'+items.map(([name,value])=>
  '<div><span>'+esc(name)+'</span><strong>'+esc(value).replace(/^([\d.:]+)\s*(\D+)$/,'$1<em>$2</em>')+'</strong></div>').join('')+'</div>';
const plots=new Map();
function trend(rows,key,title,unit='%',digits=1){
  const samples=rows.filter(k=>Number.isFinite(k.s)),last=samples.at(-1);
  const values=samples.map(k=>k[key]).filter(Number.isFinite);
  const max=unit==='%'?100:Math.max(1,Math.ceil(Math.max(...values)*10)/10);
  const start=samples[0]?.s,span=last?.s-start;
  const frame='<div class="trend"><div class="trendLabel"><span>'+title+'</span><b>'+fmt(last?.[key],unit,digits)+'</b></div>';
  if(values.length<2||!(span>0))return frame+'<div class="noData">等待连续采样</div></div>';
  let path='',area='',previous,open=0;
  const X=s=>(s.s-start)*400/span,Y=s=>94-88*bound(s[key]/max,0,1);
  for(const s of samples){
    if(!Number.isFinite(s[key])){previous=null;continue}
    const x=X(s),y=Y(s),joined=previous&&s.s-previous.s<=4;
    path+=(joined?' L':' M')+x.toFixed(2)+' '+y.toFixed(2);
    if(joined)area+='L'+x.toFixed(2)+' '+y.toFixed(2);
    else{if(area)area+='L'+open.toFixed(2)+' 94Z';area+='M'+x.toFixed(2)+' 94L'+x.toFixed(2)+' '+y.toFixed(2)}
    open=x;previous=s;
  }
  area+='L'+open.toFixed(2)+' 94Z';
  plots.set(key,{samples:samples.filter(s=>Number.isFinite(s[key])),start,span,max,unit,digits});
  return frame+'<div class="plot" data-plot="'+key+'"><span>'+max+unit+'</span><span>0</span><div class="canvas"><svg viewBox="0 0 400 96" preserveAspectRatio="none" role="img" aria-label="'+title+'的采样趋势">'+
    '<path class="gridline" d="M0 6H400M0 50H400M0 94H400"/><path class="area" d="'+area+'"/><path class="curve" d="'+path+'"/></svg><i class="cursor" hidden></i><output hidden></output></div></div>'+
    '<div class="axis"><span>'+fmtAt(start)+'</span><span>'+fmtAt(last.s)+'</span></div></div>';
}
let probe=null;
function readPlot(){
  qa('#insights .plot').forEach(el=>{
    const on=probe?.key===el.dataset.plot,line=el.querySelector('.cursor'),out=el.querySelector('output');
    line.hidden=out.hidden=!on;
    if(!on)return;
    const p=plots.get(probe.key),at=p.start+probe.k*p.span;
    const s=p.samples.reduce((a,b)=>Math.abs(b.s-at)<Math.abs(a.s-at)?b:a),x=(s.s-p.start)*100/p.span;
    line.style.left=x+'%';line.style.setProperty('--y',(94-88*bound(s[probe.key]/p.max,0,1))/96*100+'%');
    out.textContent=fmt(s[probe.key],p.unit,p.digits)+'　'+fmtAt(s.s);
    out.style.left=bound(x,12,88)+'%';
  });
}
// 每名人员从发现到送达的时间带，全部取自目标记录里的时间戳。
function rescueTimeline(){
  const people=S.targets.filter(t=>t.kind==='victim'&&Number.isFinite(t.times?.found));
  if(!people.length)return '<div class="noData">发现人员后，这里显示每处救援的用时</div>';
  const end=Math.max(1,S.elapsed||0),x=v=>(bound(v,0,end)*100/end).toFixed(2)+'%';
  const phases=[['found','verified','赶往现场'],['verified','answered','询问'],['answered','delivered','派车送达']];
  return '<div class="gantt"><div class="legendRow">'+phases.map((p,i)=>'<span><i class="p'+i+'"></i>'+p[2]+'</span>').join('')+'<span><i class="tick"></i>人工核查</span></div>'+people.map(t=>{
    let bars='';
    phases.forEach(([a,b,name],i)=>{
      const from=t.times[a];if(!Number.isFinite(from))return;
      const to=t.times[b],open=!Number.isFinite(to);
      if(open&&(i===2?!['待支援','支援中'].includes(t.status):t.rejected||!['待核查','核查中','询问中'].includes(t.status)))return;
      bars+='<i class="p'+i+(open?' open':'')+'" style="left:'+x(from)+';width:calc('+x((open?end:to)-from)+' - 2px)" title="'+name+' '+fmt((open?end:to)-from,' 秒',1)+(open?'，进行中':'')+'"></i>';
    });
    if(Number.isFinite(t.times.confirmed))bars+='<i class="tick" style="left:'+x(t.times.confirmed)+'" title="人工核查 '+fmtAt(t.times.confirmed)+'"></i>';
    return '<div class="lane"><button class="plain" data-inspect="'+esc(t.id)+'">'+esc(t.id)+'</button><div>'+bars+'</div><span>'+esc(t.status)+'</span></div>';
  }).join('')+'<div class="lane scale"><span></span><div><time>00:00:00</time><time>'+fmtAt(end)+'</time></div><span></span></div></div>';
}
function channels(m){
  const names={panel:'面板',text:'文字',speech:'语音',gesture:'手势'},rows=Object.entries(names).map(([k,n])=>[n,m.channels?.[k]||0]),max=Math.max(1,...rows.map(r=>r[1]));
  return '<div class="bars">'+rows.map(([n,v])=>'<div title="'+n+' '+v+' 次"><span>'+n+'</span><i><b style="width:'+v*100/max+'%"></b></i><strong>'+v+'</strong></div>').join('')+'</div>';
}
function analysis(tab='mission'){
  modal('任务分析','<div class="analysisHead"><div class="switch" role="group" aria-label="分析类别">'+
    [['mission','搜救进度'],['vision','定位精度'],['dispatch','调度记录'],['system','性能与交互']].map(([k,title])=>'<button data-tab="'+k+'">'+title+'</button>').join('')+
    '</div><span id="liveNote"></span></div><div id="insights"></div>',[['关闭',''],['生成救援报告','solid',()=>{$('report').click();return false}]]);
  $('modal').className='wide analysis';
  page='analysis';analysisTab=tab;
  qa('#modal [data-tab]').forEach(b=>b.onclick=()=>{
    analysisTab=b.dataset.tab;$('body').scrollTop=0;probe=null;updateAnalysis();
  });
  $('insights').onclick=e=>{
    const el=e.target.closest('[data-inspect]');
    if(el&&target(el.dataset.inspect))details(el.dataset.inspect);
  };
  $('insights').onpointermove=e=>{
    const el=e.target.closest('.canvas');
    if(!el){if(probe){probe=null;readPlot()}return}
    const box=el.getBoundingClientRect();
    probe={key:el.parentNode.dataset.plot,k:bound((e.clientX-box.left)/box.width,0,1)};readPlot();
  };
  $('insights').onpointerleave=()=>{probe=null;readPlot()};
  updateAnalysis();
}
function updateAnalysis(){
  const m=S.metrics||{},hist=m.history||[];
  const seconds=x=>fmt(x,' 秒',1),metres=x=>fmt(x,' m',3);
  qa('#modal [data-tab]').forEach(el=>el.setAttribute('aria-pressed',String(analysisTab===el.dataset.tab)));
  text('liveNote',!connected?'连接中断，数据已冻结':!S.ready?'等待仿真数据':'本轮运行 '+fmtAt(S.elapsed));
  qa('#buttons button').at(-1).disabled=!connected;
  let html='';
  if(analysisTab==='mission'){
    html=facts([
      ['探索覆盖',fmt(S.coverage,'%',1)],['发现人员',fmt(m.found,' 处')],['已人工核查',fmt(m.confirmed,' 处')],['已交付物资',fmt(m.delivered,' 处')]
    ],'keyFacts')+
    '<h3>救援时间带</h3>'+rescueTimeline()+
    '<div class="charts">'+trend(hist,'coverage','探索覆盖率')+trend(hist,'found','已发现人员标记','',0)+'</div>'+
    facts([['首次发现人员',seconds(m.first_s)],['每分钟发现',fmt(m.found_per_min,' 处',2)],['发现至近距复核',seconds(m.verify_s)],['发现至送达',seconds(m.support_s)],
      ['待人工核查',fmt(m.pending,' 处')],['求救信号',fmt(m.signals,' 处')],['风险目标',fmt(m.hazards,' 处')],['已驳回',fmt(m.rejected,' 处')]])+
    '<small>按人员标记计数，不含未核实的信号和误报。复核与送达时间取已完成样本的中位数。横轴为本轮运行时间，缺少样本时显示 —。</small>';
  }else if(analysisTab==='vision'){
    const cols=[['全部观测',m],['无人机，俯视投影',m.air||{}],['地面车，透视定位',m.ground||{}]];
    const rows=[['有效帧 / 尝试帧',a=>fmt(a.fix_ok)+' / '+fmt(a.fix_n)],['有效率',a=>fmt(a.fix_pct,'%',1)],['平均误差',a=>metres(a.error_mean)],['P95 误差',a=>metres(a.error_p95)],['最大误差',a=>metres(a.error_max)],['融合后均值',a=>metres(a.fused_mean)]];
    html=facts([['有效率',fmt(m.fix_pct,'%',1)],['平均误差',metres(m.error_mean)],['P95 误差',metres(m.error_p95)],['融合后均值',metres(m.fused_mean)]],'keyFacts')+
      '<h3>按设备对比</h3><table class="grid"><thead><tr><th></th>'+cols.map(c=>'<th>'+c[0]+'</th>').join('')+'</tr></thead><tbody>'+rows.map(([n,f])=>'<tr><th>'+n+'</th>'+cols.map(c=>'<td>'+f(c[1])+'</td>').join('')+'</tr>').join('')+'</tbody></table>'+
      '<small>以 Gazebo 布置位置为对照。前三项误差来自单帧定位，末项为多帧融合后的平均误差。P95 表示第 95 百分位，缺少有效帧时不估算误差。</small>';
  }else if(analysisTab==='dispatch'){
    html=facts([['累计派单',fmt(m.dispatches,' 次')],['改派',fmt(m.reassignments,' 次')],['人工介入',fmt(m.interventions,' 次')],['任务完成率',fmt(m.completed_pct,'%',1)]],'keyFacts')+
      '<h3>最近的调度</h3><div class="decisionGrid">'+[...(S.decisions||[])].reverse().map(d=>'<div>'+decisionCard(d)+
        (target(d.target)?'<button class="plain visit" data-inspect="'+esc(d.target)+'">查看目标 '+esc(d.target)+icon('next')+'</button>':'')+'</div>').join('')+'</div>'+
      (!S.decisions?.length?'<div class="noData">等待首次派单</div>':'')+
      '<small>派单后预计用时不含转弯、避障和暂停。按目标和任务类型去重统计完成率，核查以取得询问结果为准，支援以送达为准。</small>';
  }else{
    html=facts([['整机 CPU',fmt(m.cpu,'%',1)],['整机内存',fmt(m.ram,'%',1)],['内存峰值',fmt(m.ram_peak,'%',1)],['当前实时率',fmt(m.rtf,'',2)]],'keyFacts')+
    '<div class="charts">'+trend(hist,'ram','整机内存占用')+trend(hist,'rtf','Gazebo 实时率','',2)+'</div>'+
    '<h3>指挥渠道</h3>'+channels(m)+
    facts([['平均实时率',fmt(m.rtf_mean,'',2)],['指令往返',fmt(m.rtt_ms,' ms',1)],['手势延迟',fmt(m.gesture_ms,' ms',1)],['语音延迟',fmt(m.speech_ms,' ms',1)],
      ['语音样本',fmt(m.speech_n,' 次')],['语音拒识率',fmt(m.speech_reject_pct,'%',1)],['人工介入',fmt(m.interventions,' 次')],['遥测采样',fmt(m.samples,' 次')]])+
    '<small>延迟取中位数。语音延迟从停止输入计至识别输出。拒识率仅统计语音识别环节，不含语义解析与调度驳回。暂无实测值时显示 —。</small>';
  }
  swapHTML('insights',html+(m.write_failed?'<p class="blocked">部分采样未写入，请检查日志目录和磁盘空间。</p>':''));
  if(probe)readPlot();
}
function openIncidents(point=null,u=null,v=null){
  closeAll();cancelPlace();contextPoint=point;
  text('injectLocation',point?fmtPoint(point.x,point.y):'选定事件后，在地图上点击放置');
  const box=$('injectBox');show('injectBox');
  box.style.right=point?'auto':'12px';
  box.style.left=point?bound(u,6,$('mapspace').clientWidth-box.offsetWidth-6)+'px':'auto';
  box.style.top=point?bound(v,6,$('mapspace').clientHeight-box.offsetHeight-6)+'px':'50px';
}
function place(kind,device){
  closeAll();placing={kind,device};
  $('placeBar').querySelector('span').textContent=kind==='goto'?'在地图上点击'+byName(device)+'的目的地':'点击地图放置'+KINDS[kind];
  show('placeBar');$('atlas').classList.add('placing');
}
function resolvePoint(kind,point,id){
  const x=Number(point.x.toFixed(2)),y=Number(point.y.toFixed(2));
  cancelPlace();dropClose();
  if(kind==='goto'){
    confirmAction('定点导航','让'+byName(id)+'前往 '+fmtPoint(x,y)+'？','goto',{x,y,device:id},'solid');return;
  }
  const data={kind,x,y};
  if(kind!=='victim'){
    confirmAction('添加'+KINDS[kind],'将模拟事件放置在 '+fmtPoint(x,y)+'。','inject',data);return;
  }
  modal('添加模拟被困人员','<p>放置坐标　'+esc(fmtPoint(x,y))+'</p><label>模拟情况<select id="profile"><option value="normal">能回应，暂无明显伤情</option><option value="injured">受伤且无法移动</option><option value="group">多人被困</option><option value="silent">无回应，等待核查</option></select></label>'+
    '<label>自定义模拟回应（可选）<textarea id="reply" maxlength="90" placeholder="留空则使用所选情况的默认回应"></textarea></label><small>机器人需要在现场发现该人员后才能接收线索。</small>',
    [cancelBtn,['放置人员','solid',()=>post('inject',{...data,profile:$('profile').value,reply:$('profile').value==='silent'?'':$('reply').value.trim()})]]);
  $('profile').onchange=()=>{$('reply').disabled=$('profile').value==='silent'};
}
function hint(point,hit,u,v){
  text('coordinates',point&&inside(point)?fmtPoint(point.x,point.y):'长按框选，右键添加险情');
  const tip=$('mapTip');
  if(!hit||placing||order||!$('injectBox').hidden||!$('layerBox').hidden){show('mapTip',false);return}
  const d=hit.data;
  tip.textContent=(hit.kind==='device'?[fullName(d.id),d.task||d.state]:[d.id+' · '+KINDS[d.kind],d.status]).join('\n')+'\n'+fmtPoint(d.x,d.y)+(d.kind==='signal'?'\n模拟搜索半径 0.95 m':'');
  show('mapTip');
  tip.style.left=bound(u+13,5,$('mapspace').clientWidth-tip.offsetWidth-5)+'px';
  tip.style.top=bound(v+13,5,$('mapspace').clientHeight-tip.offsetHeight-5)+'px';
}
const atlas=new Atlas($('atlas'),{
  clear:dropClose,hint,order:openOrder,
  orbit:on=>$('turnLeft').setAttribute('aria-pressed',String(on)),
  lost:()=>{closeLens();chooseMap('photo');$('view3d').disabled=true;toast('三维显示中断，已切换到平面影像',true)},
  follow:id=>{$('followUnit').setAttribute('aria-pressed',String(!!id))},
  click:(point,hit)=>{
    if(placing){
      if(!inside(point)){toast('请选择园区边框以内的位置',true);return}
      resolvePoint(placing.kind,point,placing.device);return;
    }
    if(hit?.kind==='device')post('select',{device:hit.data.id});
    else if(hit?.kind==='target')details(hit.data.id);
  },
  menu:(point,u,v)=>{
    if(!connected){toast('请先连接仿真',true);return}
    if(!inside(point)){toast('请选择园区边框以内的位置',true);return}
    openIncidents(point,u,v);
  }
});
/* 拖拽指挥与统一命令。松手只弹出核对面板，点「执行」才下发，后端仍会对打断核查等情况再次确认。 */
let order=null,crew=new Set(devices),lens=null;
const working=d=>['询问','留守','支援','取物资','重拍'].includes(d?.state);
const openCase=t=>isPerson(t)&&['待核查','未回应','待复核','受阻'].includes(t.status);
function closeOrder(){order=null;show('orderBox',false);atlas.clearOrder()}
function fields(b){const r=v=>Number(v.toFixed(2));return {x0:r(Math.min(b.x0,b.x1)),y0:r(Math.min(b.y0,b.y1)),x1:r(Math.max(b.x0,b.x1)),y1:r(Math.max(b.y0,b.y1))}}
function openOrder(d,u,v){
  if(!connected||S.estop){atlas.clearOrder();return}
  closeAll();cancelPlace();atlas.pendingOrder=d;atlas.draw();
  setTool(false);
  order={...d,u,v};
  if(d.act==='box')crew=new Set(devices.filter(id=>dispatchable(device(id))));
  if(d.act==='shove')crew=new Set();
  $('orderBox').rendered='';updateOrder();show('orderBox');seat();
}
function seat(){
  const box=$('orderBox'),room=$('mapspace');let x=order.u+16,y=order.v+10;
  if(order.act==='box'){
    const q=[[order.box.x0,order.box.y0],[order.box.x1,order.box.y0],[order.box.x1,order.box.y1],[order.box.x0,order.box.y1]].map(p=>atlas.project(...p));
    const a=Math.min(...q.map(p=>p[0])),b=Math.max(...q.map(p=>p[0]));y=Math.min(...q.map(p=>p[1]));
    x=b+12+box.offsetWidth<room.clientWidth-46?b+12:a-12-box.offsetWidth;
  }
  box.style.left=bound(x,6,Math.max(6,room.clientWidth-box.offsetWidth-48))+'px';
  box.style.top=bound(y,48,Math.max(48,room.clientHeight-box.offsetHeight-8))+'px';
}
const chip=(id,on,off,note)=>'<button class="chip" data-chip="'+id+'" aria-pressed="'+on+'" '+(off?'disabled':'')+' style="--c:'+TEAM[id]+'" title="'+esc(note)+'"><i></i>'+byName(id)+'</button>';
const standing=d=>!d?.online?'离线':lowPower(d)?'低电量':working(d)?d.state+'中，不会被打断':d.state;
function updateOrder(){
  if(!order)return;
  let html='';
  if(order.act==='box'){
    const b=fields(order.box),info=atlas.inspect(b),open=info.targets.filter(openCase),blocks=info.targets.filter(t=>t.kind==='block'&&t.status!=='清障中'),risks=info.targets.filter(t=>['fire','hazard'].includes(t.kind));
    const team=devices.filter(id=>crew.has(id)&&dispatchable(device(id))),cars=team.filter(id=>id!=='uav'&&!working(device(id)));
    const plan=!team.length?'请至少选择一台设备':
      [open.length&&cars.length?'地面车就近核查 '+open.slice(0,cars.length).map(t=>t.id).join('、')+(cars.length>open.length?'，其余在选区搜索':''):cars.length?cars.map(byName).join('、')+'分片搜索选区':'',team.includes('uav')&&!working(device('uav'))?'无人机低空巡逻选区':'',
       team.filter(id=>working(device(id))).map(id=>byName(id)+'保持'+device(id).state).join('，')].filter(Boolean).join('；');
    html='<div class="orderHead"><b>'+(b.x1-b.x0).toFixed(1)+' × '+(b.y1-b.y0).toFixed(1)+' m</b><span>已探索 '+info.seen.toFixed(0)+'%</span><button class="icon" data-do="close" title="取消">'+icon('x')+'</button></div>'+
      '<div class="orderFacts"><span class="'+(open.length?'hot':'')+'">待核查人员 <b>'+open.length+'</b></span><span>障碍 <b>'+blocks.length+'</b></span><span>风险点 <b>'+risks.length+'</b></span></div>'+
      '<div class="chips" role="group" aria-label="参与设备">'+devices.map(id=>chip(id,crew.has(id)&&dispatchable(device(id)),!dispatchable(device(id)),standing(device(id)))).join('')+'</div>'+
      '<button class="launch" data-do="rally" '+(team.length?'':'disabled')+'>'+icon('target')+'紧急救援</button><p>'+esc(plan)+'</p>'+
      '<div class="orderGrid"><button data-do="muster" '+(team.length?'':'disabled')+'>'+icon('pin')+'集结到中心</button><button data-do="patrol" '+(dispatchable(device('uav'))?'':'disabled')+'>'+icon('low')+'低空巡逻</button>'+
      '<button data-do="lens">'+icon('zoom')+'局部放大</button>'+(blocks.length?'<button data-do="clear" data-id="'+esc(blocks[0].id)+'">'+icon('push')+'推开 '+esc(blocks[0].id)+'</button>':'<button data-do="fly">'+icon('fit')+'镜头移入</button>')+'</div>';
  }else if(order.act==='send'){
    const d=device(order.id),t=order.to&&target(order.to),air=order.id==='uav';
    const text=t?(air?'飞到 '+t.id+' 上空侦察':isPerson(t)?'前往核查 '+t.id+'，到场后自动询问':'停在 '+t.id+' 外侧 3 m 处'):'前往 '+fmtPoint(order.point.x,order.point.y);
    const why=!dispatchable(d)?standing(d)+'，不能派出':working(d)?'正在'+d.state+'，请先完成当前任务':'';
    html='<div class="orderHead"><b><i style="background:'+TEAM[order.id]+'"></i>'+byName(order.id)+(t?' → '+esc(t.id):' 定点')+'</b><button class="icon" data-do="close" title="取消">'+icon('x')+'</button></div><p>'+esc(why||text)+'</p>'+
      '<div class="orderGrid"><button data-do="close">取消</button><button class="solid" data-do="send" '+(why?'disabled':'')+'>执行</button></div>';
  }else{
    const t=target(order.id),cars=['g1','g2'];
    if(!t){closeOrder();return}
    html='<div class="orderHead"><b>推移 '+esc(t.id)+'　'+order.plan.d.toFixed(1)+' m</b><button class="icon" data-do="close" title="取消">'+icon('x')+'</button></div><p>地面车绕到背面，放下推板后以 0.42 m/s 直线推移。遇阻即停。</p>'+
      '<div class="chips" role="group" aria-label="作业车辆">'+cars.map(id=>chip(id,crew.has(id),!dispatchable(device(id))||working(device(id)),standing(device(id)))).join('')+'<span>'+(crew.size?'':'未指定时自动选近车')+'</span></div>'+
      '<div class="orderGrid"><button data-do="close">取消</button><button class="solid" data-do="shove">执行</button></div>';
  }
  swapHTML('orderBox',html);
}
async function runOrder(what,btn){
  const o=order;if(!o)return;
  if(what==='close'){closeOrder();return}
  if(what==='lens'||what==='fly'){
    const b=fields(o.box);closeOrder();
    if(what==='lens'&&atlas.mode==='3d')openLens(b);else focusBox(b);
    return;
  }
  const units=devices.filter(id=>crew.has(id)&&dispatchable(device(id))).join(','),b=o.box&&fields(o.box);
  const calls={rally:()=>post('rally',{...b,units}),patrol:()=>post('patrol',b),
    muster:()=>post('muster',{x:Number(((b.x0+b.x1)/2).toFixed(2)),y:Number(((b.y0+b.y1)/2).toFixed(2)),units}),
    clear:()=>post('clear',{target:btn?.dataset.id}),
    send:()=>post('goto',{device:o.id,...(o.to?{target:o.to}:{x:Number(o.point.x.toFixed(2)),y:Number(o.point.y.toFixed(2))})}),
    shove:()=>post('clear',{target:o.id,x:Number(o.plan.x.toFixed(2)),y:Number(o.plan.y.toFixed(2)),...(crew.size?{device:[...crew][0]}:{})})};
  const ok=calls[what]&&await calls[what]();
  if(ok&&order===o)closeOrder();
}
const span=b=>Math.max((b.x1-b.x0)/50,(b.y1-b.y0)/40);
function focusBox(b){atlas.moved=true;atlas.look((b.x0+b.x1)/2,(b.y0+b.y1)/2,bound(.62/span(b),1.2,9))}
function openLens(b){
  show('lens');lens={cam:[(b.x0+b.x1)/2,(b.y0+b.y1)/2,bound(.95/span(b),1.6,12),atlas.cam[3],.78],from:b};
  text('lensName','局部放大　'+(b.x1-b.x0).toFixed(0)+' × '+(b.y1-b.y0).toFixed(0)+' m');placeLens();
}
function placeLens(){
  if(!lens||$('lens').hidden)return;
  const g=$('lensGlass');lens.box=[$('lens').offsetLeft+g.offsetLeft,$('lens').offsetTop+g.offsetTop,g.clientWidth,g.clientHeight];
  atlas.lens=atlas.mode==='3d'?lens:null;atlas.draw();
}
function closeLens(){show('lens',false);lens=atlas.lens=null;atlas.draw()}
function setTool(on){atlas.setTool(on);$('boxTool').setAttribute('aria-pressed',String(!!on))}
function wholeTeam(action){
  cancelPlace();closeOrder();
  if(action==='boxTool'){setTool(!atlas.tool);return}
  if(action==='rally'){
    const open=S.targets.filter(openCase),free=devices.filter(id=>dispatchable(device(id))&&!working(device(id)));
    modal('全队紧急救援','<p>'+(open.length?'把 '+open.map(t=>t.id).join('、')+' 提为高优先，地面车就近赶去核查。':'目前没有待核查人员，地面车分片搜索全园区。')+'无人机同时低空巡逻。</p><p>参与设备　'+(free.map(byName).join('、')||'暂无空闲设备')+'</p><small>正在询问、留守或支援的车辆不会被打断。</small>',
      [cancelBtn,['立即出动','launch',()=>post('rally')]]);
  }else if(action==='patrol')confirmAction('低空巡逻','无人机降到离地 5.2 m，以 5.6 m/s 沿航带扫过全园区，遇建筑自动爬升。发现人员标记后悬停观察，未见位移的提为高优先，单独巡逻不会派车。','patrol',{},'solid');
  else post(action,{device:'all'});
}
function bindOrders(){
  $('orderBox').onclick=e=>{
    const c=e.target.closest('[data-chip]'),b=e.target.closest('[data-do]');
    if(c){const id=c.dataset.chip;if(order.act==='shove'){const on=crew.has(id);crew.clear();if(!on)crew.add(id)}else crew.has(id)?crew.delete(id):crew.add(id);updateOrder();$('orderBox').querySelector('[data-chip="'+id+'"]')?.focus({preventScroll:true});return}
    if(b&&!b.disabled){b.disabled=true;runOrder(b.dataset.do,b).finally(()=>{b.disabled=false})}
  };
  qa('#orders button').forEach(b=>b.onclick=()=>wholeTeam(b.dataset.order));
  $('lensClose').onclick=closeLens;
  $('lensFly').onclick=()=>{const c=lens.cam;closeLens();atlas.moved=true;atlas.flyCam([c[0],c[1],c[2]*.8,c[3],c[4]])};
  const glass=$('lensGlass');let hold=null;
  glass.onwheel=e=>{e.preventDefault();lens.cam[2]=bound(lens.cam[2]*(e.deltaY<0?1.2:1/1.2),1.4,16);atlas.draw()};
  glass.onpointerdown=e=>{glass.setPointerCapture(e.pointerId);hold={x:e.clientX,y:e.clientY,cam:[...lens.cam],spin:e.button===2};atlas.lensDrag=true};
  glass.onpointermove=e=>{
    if(!hold)return;const dx=e.clientX-hold.x,dy=e.clientY-hold.y,c=lens.cam;
    if(hold.spin){c[3]=hold.cam[3]+dx*.008;c[4]=bound(hold.cam[4]+dy*.006,.34,1.56)}
    else{const v=atlas.viewOf(hold.cam,...lens.box.slice(2),lens.box[2]/2,lens.box[3]/2),k=v.dist/v.F,a=hold.cam[3];const rx=-dx*k,ry=dy*k/Math.sin(hold.cam[4]);c[0]=bound(hold.cam[0]+rx*Math.cos(a)+ry*Math.sin(a),-25,25);c[1]=bound(hold.cam[1]-rx*Math.sin(a)+ry*Math.cos(a),-20,20)}
    atlas.draw();
  };
  glass.onpointerup=glass.onpointercancel=()=>{hold=null;atlas.lensDrag=false};
  glass.oncontextmenu=e=>e.preventDefault();
  $('turnLeft').onclick=()=>atlas.setOrbit(!atlas.orbit);$('north').onclick=()=>atlas.northUp();
  document.addEventListener('keydown',e=>{
    if(e.ctrlKey||e.altKey||e.metaKey||e.target.closest('input,textarea,select')||!$('modal').hidden&&!$('modal').classList.contains('targetDetail')||displayedId!=null)return;
    if(e.key.toLowerCase()==='b'&&connected&&!S.estop){closeOrder();setTool(!atlas.tool)}
    const id=devices[+e.key-1];
    if(id&&device(id)){if(S.selected===id)lookAt(id);else post('select',{device:id})}
  });
}
function lookAt(id){const d=device(id);if(d){atlas.moved=true;atlas.look(d.x,d.y,Math.max(2.4,atlas.mode==='3d'?2.4:atlas.zoom))}}
async function start3d(){
  try{
    atlas.stage=new Stage($('stage'));
    await atlas.stage.load();
    if(atlas.codes)atlas.masks('sweep');
    $('stage').addEventListener('webglcontextlost',e=>{e.preventDefault();atlas.stage.ok=false;atlas.handlers.lost()});
    show('view3d');
    // 没有显卡加速时默认用平面影像，仍可手动切到三维
    if(!atlas.stage.soft)chooseMap('3d');
  }catch(err){console.warn('三维沙盘不可用',err);show('view3d',false)}
}

function guide(){
  const part=(title,...body)=>'<section><h3>'+title+'</h3>'+body.map(p=>'<p>'+p+'</p>').join('')+'</section>';
  modal('操作指南',
    part('联合搜索','点击“联合搜救”启动全队，授权编队按任务计划核查人员并调运模拟物资。点击左侧设备或地图上的机器人图标选择调度对象，被选中的设备会展开调度面板，再选择区域，或点“定点”后在地图上点选。')+
    part('看懂地图','暗处尚未探索。无人机初扫过的区域呈冷色微光，地面激光确认后完全点亮，刚刚观测到的位置会短暂发亮。影像只在已探索范围内显示，切换到“栅格”可单独查看传感器数据。',
      '橙色方框是无人机相机此刻覆盖的地面，扇形是地面车的前视范围。实线为行驶轨迹，虚线为规划路线，斜纹圆为风险区。滚轮缩放，拖动平移，右键单击布置模拟险情。三维视图中按住右键拖动可旋转，设备模型会按距离适当放大以便辨认。')+
    part('拖拽指挥','在地图空白处长按左键再拖动，框出一片区域，松手后可下达紧急救援、集结、低空巡逻或局部放大。按住设备拖到目标或地面上即可派车，按住坍塌障碍拖向空地即可让地面车把它推开。松手后都要在面板里核对，点“执行”才会下发。',
      '快捷键：B 切换框选，1、2、3 选择设备，再按一次镜头移过去，Q、E 旋转视角。')+
    part('沙盘与火光','拖动沙盘底座像转台一样旋转，右下角的环绕按钮让沙盘自动缓慢旋转，点一下画面就停。建筑只在被扫描到之后才逐步成形。建筑外形来自仿真模型，有无人机深度观测时按实测高度裁切。楼顶演练火源由无人机识别标志后入账，火光图层开关只影响显示。')+
    part('编队口令','可输入或说“全队紧急救援”“全体集结到路口”“无人机低空巡逻 A 区”“把 H12 推开”。路口指园区中央 (0, 0)，H12 须为已布置的坍塌障碍。请核对弹窗再执行。')+
    part('低空巡逻','无人机降到离地 5.2 m 快速扫过航带，遇建筑自动爬升。发现人员标记后悬停观察，观察期内没有位移就提为高优先。单独巡逻时需另行派车询问，人员情况由指挥员核查。')+
    part('人员核查与支援','点击地图标记或台账记录，右侧会打开目标详情。核对首次发现与近距复核的图片，点击图片可放大，视线受阻时可请求重拍。只有识别到人员标记且有证据后，才能确认人员。误报驳回后仍可从台账重新开启核查。',
      '“待复核”表示未再次看清标志，“受阻”表示路线不通，“未回应”表示询问后未取得有效应答。核查、询问或支援期间不能重复派车支援。')+
    part('语音与文字','点击“语音输入”，看到“请讲”后说话，再点“停止输入”。例如“一号车去办公楼”“所有设备返航”。询问被困人员期间语音输入暂时停用。波纹表示收音状态，不代表音量。',
      '打开人员详情后，输入框会保留目标编号，这时可以说“让二号车去支援他”。点击编号旁的 × 可清除关联。出现调度确认时，请检查设备和目标编号。',
      '当前语义模式为'+semanticMode()+'。“本地混合”由规则和本机模型共同解析，“纯规则”仅使用本机规则，“云端辅助”可能将难以理解的指令文字发往已配置的服务。')+
    part('手势',handHelp,'主画面跟随当前调度设备。点击小画面可切换为主画面，再点一次放大，“监控墙”可同时查看四路。')+
    part('异常、报告与退出','点击“设备编组”右侧的在线数量处理异常。任务分析可查看搜救进度、定位精度、派车原因和运行性能。生成救援报告可保存本轮证据。',
      '紧急时点击右上角“全局急停”。确认环境安全并满足复位条件后手动复位。退出前可生成救援报告，再点电源按钮结束仿真。'),
    [['知道了','solid']]);
  $('modal').className='wide guide';
}
function chooseMap(mode){
  if(atlas.setMode(mode)===false)return;
  for(const [id,k] of [['view3d','3d'],['parkView','photo'],['gridView','grid']])$(id).setAttribute('aria-pressed',String(mode===k));
  $('mapPanel').classList.toggle('in3d',mode==='3d');
  if(mode!=='3d'&&lens)closeLens();
}
function bind(){
  qa('[data-i]').forEach(b=>{b.outerHTML=icon(b.dataset.i)});
  qa('.icon[title]').forEach(b=>b.setAttribute('aria-label',b.title));
  qa('[data-close]').forEach(b=>b.onclick=closeAll);
  document.querySelector('.wave').title='收音状态指示，不代表音量';
  document.querySelector('.wave').innerHTML=Array.from({length:22},(_,i)=>'<i style="--n:'+i+'"></i>').join('');
  $('veil').onclick=closeAll;
  $('estop').onclick=()=>{cancelPlace();closeAll();post('estop',{device:'all'})};
  $('reset').onclick=()=>confirmAction('人工复位','请确认所有设备停稳、通信正常且作业环境安全。解除全局急停后，请重新核对任务。','reset',{confirm:true});
  $('shutdown').onclick=()=>confirmAction('结束仿真','确认各设备已安全停稳。关闭后将停止本轮仿真及本机摄像头与语音服务。','shutdown',{confirm:true},'emergency');
  $('guide').onclick=guide;
  $('analysis').onclick=()=>analysis();
  $('health').onclick=health;
  $('focusChip').onclick=()=>setFocus('');
  $('approve').onclick=()=>resolveApproval(true);
  $('decline').onclick=()=>resolveApproval(false);
  $('feedFit').onclick=()=>{
    const fill=$('cameras').classList.toggle('fill');
    $('feedFit').setAttribute('aria-pressed',String(fill));
    $('feedFit').querySelector('span').textContent=fill?'完整画面':'铺满画面';
    $('feedFit').title=fill?'恢复完整画面':'铺满缩略图，边缘可能裁切。放大始终显示完整画面';
  };
  $('wall').onclick=()=>setWall(!wall);
  $('view3d').onclick=()=>chooseMap('3d');
  $('parkView').onclick=()=>chooseMap('photo');
  $('gridView').onclick=()=>chooseMap('grid');
  bindOrders();
  atlas.site.onerror=()=>{chooseMap('grid');$('parkView').disabled=true;$('parkView').title='园区影像未能加载'};
  atlas.site.onload=()=>atlas.prepare();
  atlas.site.src='/site.svg';
  $('overview').onclick=()=>post('overview');
  $('report').onclick=async()=>{
    closeAll();
    if(await post('report')){
      modal('救援报告已生成','<p>本次任务报告已保存。可继续下载一份 HTML 文件，用浏览器离线查看。</p>',
        [['关闭',''],['下载报告','solid',()=>{const a=document.createElement('a');a.href='/api/report';a.download='救援报告.html';a.click()}]]);
    }
  };
  $('fullscreen').onclick=async()=>{
    try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}catch{toast('请用浏览器全屏功能',true)}
  };
  qa('[data-action]').forEach(b=>b.onclick=()=>{
    cancelPlace();
    const a=b.dataset.action;
    post(a,a==='prioritize'?{}:{device:b.dataset.device||S.selected});
  });
  $('zoneSend').onclick=()=>{cancelPlace();post('goto',{device:S.selected,zone:$('zone').value})};
  const zoneRow=document.querySelector('.zone');
  for(const k of ['pointerenter','focusin'])zoneRow.addEventListener(k,()=>atlas.hintZone($('zone').value));
  for(const k of ['pointerleave','focusout'])zoneRow.addEventListener(k,()=>atlas.hintZone(''));
  $('zone').onchange=()=>atlas.hintZone($('zone').value);
  $('gotoPoint').onclick=()=>placing?.kind==='goto'?cancelPlace():place('goto',S.selected);
  $('fault').onclick=()=>faultDialog(S.selected);
  $('voice').onclick=()=>post('voice',S.voice==='recording'?{}:{focus:activeTarget()});
  $('sendText').onsubmit=async e=>{
    e.preventDefault();
    if($('send').disabled)return;
    const cmd=$('text').value.trim();
    if(!cmd){$('text').focus();return}
    $('send').disabled=true;
    if(await post('text',{text:cmd,focus:activeTarget()})&&$('text').value.trim()===cmd)$('text').value='';
    updateCards();
  };
  $('logView').onscroll=()=>{
    const box=$('logView');isFollowing=box.scrollHeight-box.clientHeight-box.scrollTop<4;
    box.classList.toggle('scrolled',box.scrollTop>4);
    $('follow').classList.toggle('active',!isFollowing);
  };
  $('logView').onclick=e=>{const a=e.target.closest('[data-ref]');if(a)details(a.dataset.ref)};
  $('follow').onclick=()=>{isFollowing=true;$('logView').scrollTop=$('logView').scrollHeight};
  $('logTabs').onclick=e=>{
    const b=e.target.closest('[data-log]');if(!b)return;
    logFilter=b.dataset.log;isFollowing=true;
    qa('#logTabs button').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    updateLogs();
  };
  $('filter').onclick=()=>{onlyPeople=!onlyPeople;updateLedger()};
  const openRow=e=>{const row=e.target.closest('[data-tid]');if(row)details(row.dataset.tid)};
  $('rows').onclick=openRow;
  const showOnMap=e=>atlas.highlight(e.target.closest('[data-tid]')?.dataset.tid);
  for(const kind of ['pointerover','focusin'])$('rows').addEventListener(kind,showOnMap);
  for(const kind of ['pointerleave','focusout'])$('rows').addEventListener(kind,()=>atlas.highlight(null));
  $('rows').onkeydown=e=>{if(e.key==='Enter')openRow(e)};
  $('plus').onclick=()=>atlas.magnify(1.4);
  $('minus').onclick=()=>atlas.magnify(1/1.4);
  $('fit').onclick=()=>{if(lens)closeLens();atlas.fit()};
  $('followUnit').onclick=()=>{
    const on=!atlas.follow;
    atlas.setFollow(on?S.selected:null);$('followUnit').setAttribute('aria-pressed',String(on));
  };
  $('expand').onclick=()=>{dropClose();$('mapPanel').classList.toggle('focus')};
  $('add').onclick=()=>$('injectBox').hidden?openIncidents():dropClose();
  $('cancelPlace').onclick=cancelPlace;
  const options={victim:'people',signal:'signal',fire:'fire',block:'block',hazard:'target',fault:'fleet'};
  for(const [kind,ico] of Object.entries(options)){
    const b=document.createElement('button');b.innerHTML=icon(ico)+(KINDS[kind]||'设备故障');
    b.onclick=()=>{
      if(kind==='fault'){faultDialog(S.selected);return}
      if(contextPoint)resolvePoint(kind,contextPoint);else place(kind);
    };
    $('kinds').append(b);
  }
  const layerNames={aerial:'空中侦察',ground:'地面扫描',view:'相机视场',tracks:'行驶轨迹',paths:'规划路线',targets:'人员与灾情',zones:'区域名称',scenic:'楼顶火源（已探测）'};
  for(const [k,label] of Object.entries(layerNames)){
    const item=document.createElement('label');item.innerHTML='<input type="checkbox" checked>'+label;
    item.firstChild.onchange=e=>atlas.setLayer(k,e.target.checked);$('layerBox').append(item);
  }
  $('layers').onclick=()=>{const open=$('layerBox').hidden;dropClose();show('layerBox',open)};
  document.addEventListener('keydown',e=>{
    if(e.key!=='Escape')return;
    e.preventDefault();
    if(displayedId!=null){resolveApproval(false);return}
    if(order){closeOrder();return}
    if(atlas.tool){setTool(false);return}
    if(zoomedFeed||wall||!$('modal').hidden||!$('layerBox').hidden||!$('injectBox').hidden)closeAll();
    else if(placing)cancelPlace();else $('mapPanel').classList.remove('focus');
  });
  document.addEventListener('pointerdown',e=>{
    if(!e.target.closest('#injectBox,#layerBox,#layers,#add,#orderBox,#estop'))dropClose();
  });
  window.addEventListener('pagehide',()=>{
    feedSource?.close();feedSource=null;
    if(closing)return;
    const body=JSON.stringify({action:'leave'});
    if(!navigator.sendBeacon('/api/cmd',new Blob([body],{type:'application/json'}))){
      fetch('/api/cmd',{method:'POST',body,headers:{'Content-Type':'application/json'},keepalive:true}).catch(()=>{});
    }
  });
}
const settle=()=>{const box=$('survey');atlas.gutter=box.offsetLeft+box.offsetWidth+30;atlas.draw()};
new ResizeObserver(settle).observe($('survey'));
new ResizeObserver(()=>{if(isFollowing)$('logView').scrollTop=$('logView').scrollHeight}).observe($('logView'));
new ResizeObserver(placeLens).observe($('mapspace'));
bind();makeCards();makeCameras();pickFeed('g1');refresh();poll();start3d();
