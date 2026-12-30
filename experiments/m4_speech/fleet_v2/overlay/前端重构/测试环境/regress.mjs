// 功能回归：用真实鼠标和键盘事件操作界面，再到后端状态里核对结果。
// 用法：node regress.mjs dispatch|safety|ui   需要环境变量 RESCUE_PY 指向带 cv2 的 Python。
import {browser,remote,sleep} from './shot.mjs';
import {spawn} from 'node:child_process';
import {existsSync,readFileSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const here=dirname(fileURLToPath(import.meta.url)),suite=process.argv[2]||'dispatch';
const pf=join(mkdtempSync(join(tmpdir(),'rescuebot-reg-')),'port');
const bench=spawn(process.env.RESCUE_PY||'python',['-X','utf8','-B','bench.py','--port-file',pf,'--speed','2.4'],{cwd:here,stdio:'ignore'});
for(let i=0;i<150&&!(existsSync(pf)&&readFileSync(pf,'utf8'));i++)await sleep(100);
const port=+readFileSync(pf,'utf8'),op=(o,x={})=>remote(port,{op:o,...x}),state=()=>op('state');
const b=await browser();await b.size(1366,768);
let pass=0,fail=0;
const check=(name,ok,note='')=>{ok?pass++:fail++;console.log((ok?'通过  ':'失败  ')+name+(ok?'':'  '+JSON.stringify(note)))};
const until=async(fn,ms=6000)=>{const end=Date.now()+ms;let v;do{v=await fn();if(v)return v;await sleep(120)}while(Date.now()<end);return v};
// 点击元素中心，并确认该点真的落在这个元素上，没有被遮挡。
const tap=async(sel,button='left')=>{
  const p=await until(()=>b.js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});if(!e||e.disabled||e.closest('[hidden],[inert]'))return 0;e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,h=document.elementFromPoint(x,y);return e.contains(h)||h?.contains(e)&&h.tagName==='BUTTON'?[x,y]:0})()`),5000);
  if(!p)throw Error('点不到 '+sel);
  await b.click(p[0],p[1],button);
};
const btn=async label=>tap(await b.js(`(()=>{const e=[...document.querySelectorAll('#buttons button')].find(x=>x.textContent===${JSON.stringify(label)});if(!e)return '#无此按钮';e.id='pick'+Math.random().toString(36).slice(2);return '#'+e.id})()`));
const key=async k=>{for(const type of ['keyDown','keyUp'])await b.rpc('Input.dispatchKeyEvent',{type,key:k,code:k,windowsVirtualKeyCode:{Escape:27,Enter:13,Tab:9}[k]||0,...(k==='Enter'&&type==='keyDown'?{text:'\r'}:{})})};
const type=async t=>{await tap('#text');await b.rpc('Input.insertText',{text:t})};
const map=async(x,y,button='left')=>{const [u,v]=await b.js(`(()=>{const p=atlas.project(${x},${y}),r=$('atlas').getBoundingClientRect();return [p[0]+r.left,p[1]+r.top]})()`);await b.click(u,v,button)};
const hidden=sel=>b.js(`document.querySelector('${sel}').hidden`);
const dev=(s,id)=>s.devices.find(d=>d.id===id),tgt=(s,id)=>s.targets.find(t=>t.id===id);
const logged=async t=>until(async()=>(await state()).logs.some(l=>l.text.includes(t)));

const suites={
async dispatch(){
  await tap('[data-action=start]');
  check('联合搜救启动全队',await until(async()=>(await state()).devices.filter(d=>d.speed>0||d.state!=='待命').length>=2));
  await tap('#machine-g2');check('点击设备切换调度对象',await until(async()=>(await state()).selected==='g2'));
  check('调度面板移入选中设备',await until(()=>b.js("$('unit-g2').contains($('control'))")));
  check('主画面跟随调度设备',await until(()=>b.js("document.querySelector('.feed.primary').classList.contains('g2')")));
  const v=await until(async()=>(await state()).targets.find(t=>t.kind==='victim'&&t.evidence?.close&&['已支援','已回应','未回应','待支援'].includes(t.status)),30000);
  check('发现人员并取得近距证据',!!v,(await state()).targets.map(t=>[t.id,t.status]));
  await tap(`[data-tid=${v.id}]`);
  check('详情侧栏打开并关联对话',await until(async()=>!(await hidden('#modal'))&&(await state()).focus===v.id&&!(await hidden('#focusChip'))));
  check('证据图片加载',await until(()=>b.js("document.querySelectorAll('#photos img').length===2&&[...document.querySelectorAll('#photos img')].every(i=>i.naturalWidth>0)")));
  await tap('#photos .evidence');check('证据图片放大',await b.js("!!document.querySelector('.evidence[aria-expanded=true]')"));await tap('#photos .evidence');
  await btn('确认人员');await btn('确认核查');
  check('人工核查写入后端',await until(async()=>tgt(await state(),v.id).confirmed));
  check('核查结果同步到台账和顶栏',await until(()=>b.js(`$('verified').textContent==='01'&&!!document.querySelector('[data-tid=${v.id}] .badge.ok')`)));
  const v2=await until(async()=>(await state()).targets.find(t=>t.kind==='victim'&&t.id!==v.id&&['未回应','已回应'].includes(t.status)),25000);
  check('第二名人员完成询问',!!v2);
  if(v2){
    // 可派的车随时可能转入询问，此时界面会拒绝并提示，等它空出来再派。
    let opened=false;
    for(let i=0;i<4&&!opened;i++){
      await until(async()=>{const s=await state(),t=tgt(s,v2.id);return ['g1','g2'].some(k=>k!==t.assigned&&['搜索','待命','返航'].includes(dev(s,k).state))},15000);
      if(await hidden('#modal'))await tap(`[data-tid=${v2.id}]`);await btn('派车支援');
      opened=await until(()=>b.js("$('modalTitle').textContent.startsWith('派车支援')"),900);
    }
    check('派车支援对话框',opened,(await state()).devices.map(d=>[d.id,d.state]));
    await btn('确认支援');
    // 所选车辆正在执行核查时，后端会要求再确认一次。
    if(await until(async()=>!(await hidden('#approval')),700))await tap('#approve');
    check('支援任务由后端执行',await until(async()=>['待支援','支援中','已支援'].includes(tgt(await state(),v2.id).status),3500),[await b.js("$('modalTitle').textContent+' / '+$('toasts').textContent"),(await state()).devices.map(d=>[d.id,d.state,d.target]),tgt(await state(),v2.id).status,(await state()).logs.slice(-5).map(l=>l.text)]);
    await key('Escape');await tap(`[data-tid=${v2.id}]`);await btn('驳回误报');await btn('确认驳回误报');
    check('驳回误报',await until(async()=>tgt(await state(),v2.id).rejected));
    await key('Escape');await tap(`[data-tid=${v2.id}]`);await btn('重新核查');await btn('确认重新核查');
    check('重新开启核查',await until(async()=>!tgt(await state(),v2.id).rejected));
  }
  await key('Escape');await tap('#overview');check('三维场景指令送达',!(await b.js("!!document.querySelector('.toast.bad')")));
  await tap('#report');check('生成救援报告',await until(()=>b.js("$('modalTitle').textContent==='救援报告已生成'"),12000));
  check('报告可下载',await b.js("fetch('/api/report').then(async r=>r.ok&&(await r.text()).includes('</html>'))"));
  await key('Escape');await tap('[data-action=return][data-device=all]');
  check('全体返航',await until(async()=>(await state()).devices.every(d=>['返航','待命'].includes(d.state)||d.task.includes('返航')||d.task.includes('基地')),8000),(await state()).devices.map(d=>[d.id,d.state,d.task]));
},
async safety(){
  // 询问被困人员时，后端会作废待确认口令和收音，所以语音与确认在任务启动前测。
  await b.js("$('zone').value='D'");await tap('#zoneSend');await until(async()=>dev(await state(),'g1').speed>0);
  await type('所有设备返航');await key('Enter');
  check('文字指令触发人工确认',await until(async()=>!(await hidden('#approval'))),(await state()).logs.slice(-3));
  check('确认期间工作区锁定，急停仍可点',await b.js("document.querySelector('main').inert&&(()=>{const r=$('estop').getBoundingClientRect();return $('estop').contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2))&&!$('estop').disabled})()"));
  await tap('#decline');check('取消调度后不执行',await until(async()=>!(await state()).proposal&&await hidden('#approval')));
  await type('所有设备返航');await key('Enter');await until(async()=>!(await hidden('#approval')));
  await tap('#approve');check('确认后执行',await until(async()=>dev(await state(),'g1').state==='返航'),(await state()).logs.slice(-4).map(l=>l.text));
  await op('heard',{text:'一号车去办公楼'});await until(()=>b.js("!$('voice').disabled"));
  await tap('#voice');check('语音开始收音',await until(async()=>(await state()).voice==='recording'&&!(await hidden('#voiceStage'))));
  await sleep(500);await tap('#voice');check('识别结果进入对话',await logged('语音识别 · 一号车去办公楼'),(await state()).logs.slice(-4).map(l=>l.text));
  check('对话区以指挥员身份显示',await until(()=>b.js("[...document.querySelectorAll('.entry.op')].some(e=>e.textContent.includes('一号车去办公楼'))")));
  if(await until(async()=>!(await hidden('#approval')),1500))await tap('#approve');
  await tap('[data-action=start]');await sleep(1500);
  await tap('#machine-g1');await until(async()=>(await state()).selected==='g1');
  await tap('.motion [data-action=pause]');check('暂停',await until(async()=>dev(await state(),'g1').state==='暂停'));
  await tap('.motion [data-action=resume]');check('继续',await until(async()=>dev(await state(),'g1').state!=='暂停'));
  await tap('.motion [data-action=return]');check('单车返航',await until(async()=>dev(await state(),'g1').state==='返航'||dev(await state(),'g1').task.includes('返航')));
  await b.js("$('zone').value='D';$('zone').dispatchEvent(new Event('change'))");await tap('#zoneSend');
  // 途中遇到人员会先核查、问完再续行，任务名会变，所以核对后端的受理日志
  check('按区域前往',await until(async()=>(await state()).logs.some(l=>l.text.includes('一号搜救车')&&l.text.includes('前往 D 区'))),(await state()).logs.slice(-8).map(l=>l.text));
  await op('camera',{on:true,gesture:'握拳 93%',event:'fist'});await sleep(400);
  check('手势画面与识别结果显示',await until(()=>b.js("document.querySelector('.feed.hand').classList.contains('streaming')&&$('gesture').textContent.includes('握拳')")));
  // 遮挡最严重的时候点急停：分析窗口打开中。
  await tap('#analysis');const t0=Date.now();await tap('#estop');
  check('窗口打开时急停立即生效',await until(async()=>(await state()).estop));console.log('      急停点击到后端锁定 '+(Date.now()-t0)+' ms（含自动化定位）');
  check('急停后显示警示和锁定边框',await until(()=>b.js("!$('alarm').hidden&&document.body.classList.contains('locked')&&!$('reset').hidden")));
  check('急停后运动指令全部禁用',await b.js("[...document.querySelectorAll('[data-action]')].every(e=>e.disabled)&&$('zoneSend').disabled&&$('gotoPoint').disabled&&$('voice').disabled"));
  check('急停按钮保持可用',await b.js("!$('estop').disabled"));
  check('急停后设备停稳',await until(async()=>(await state()).devices.every(d=>!d.speed)));
  await until(async()=>(await state()).can_reset);await tap('#reset');
  check('复位需要人工确认',!(await hidden('#modal'))&&(await state()).estop);
  await btn('确认人工复位');check('复位成功',await until(async()=>!(await state()).estop));
  check('复位后不自动恢复任务',(await state()).devices.every(d=>!d.speed));
  await op('outage',{on:true});check('断连后提示数据冻结',await until(()=>b.js("document.body.classList.contains('offline')&&$('alarm').textContent.includes('连接中断')"),7000));
  check('断连时禁用调度，急停可点',await b.js("$('zoneSend').disabled&&$('voice').disabled&&!$('estop').disabled"));
  await op('outage',{on:false});check('恢复连接',await until(()=>b.js("!document.body.classList.contains('offline')"),7000));
},
async ui(){
  await tap('#fault');await btn('确认模拟故障');check('模拟故障',await until(async()=>/故障/.test(dev(await state(),'g1').state)));
  await tap('#health');check('异常面板列出故障设备',await until(()=>b.js("!!document.querySelector('.healthRow.attention [data-resolve=restore]')")));
  await tap('[data-resolve=restore]');await btn('确认恢复设备');check('恢复设备',await until(async()=>!/故障/.test(dev(await state(),'g1').state)));await key('Escape');
  await op('battery',{device:'g2',value:9});await tap('#machine-g2');
  check('低电量禁止派单',await until(()=>b.js("$('zoneSend').disabled&&!!document.querySelector('#unit-g2 .gauge.critical')")));
  await op('battery',{device:'g2',value:90});await tap('#machine-g1');await until(async()=>(await state()).selected==='g1');
  await tap('#gotoPoint');check('进入地图选点',!(await hidden('#placeBar')));await key('Escape');check('Esc 取消选点',await hidden('#placeBar'));
  await tap('#gotoPoint');await map(-1.5,-6);await btn('确认定点导航');check('定点导航',await until(async()=>dev(await state(),'g1').path?.length||dev(await state(),'g1').speed>0));
  const n=(await state()).targets.length;
  await map(12,0,'right');check('右键打开险情面板',!(await hidden('#injectBox')));
  await tap('#kinds button:nth-child(3)');await btn('确认添加火灾区域');check('布置火灾区域',await until(async()=>(await state()).logs.some(l=>/火/.test(l.text))||(await state()).targets.length>n),await b.js("$('toasts').textContent+$('modalTitle').textContent"));
  await tap('#add');await tap('#kinds button:nth-child(1)');await map(-1.6,8);
  check('被困人员布置表单',await until(()=>b.js("!!$('profile')&&!!$('reply')")));await b.js("$('profile').value='silent';$('profile').onchange()");check('无回应时禁用自定义回应',await b.js("$('reply').disabled"));
  await btn('放置人员');check('布置被困人员',await until(async()=>await b.js("/正在布置 V/.test($('toasts').textContent)&&$('modal').hidden")),await b.js("$('toasts').textContent"));await key('Escape');
  await tap('#gridView');check('切换栅格',await b.js("!atlas.reference"));await tap('#parkView');
  await tap('#layers');await tap('#layerBox label:nth-child(4) input');check('图层开关',await b.js("!atlas.layers.tracks"));await tap('#layerBox label:nth-child(4) input');await key('Escape');
  await tap('#plus');check('地图放大',await until(()=>b.js("atlas.zoom>1.3")));await tap('#fit');check('视角复位',await until(()=>b.js("atlas.zoom===1")));
  await tap('#followUnit');check('镜头跟随',await b.js("atlas.follow==='g1'"));await tap('#fit');check('复位时退出跟随',await b.js("!atlas.follow&&$('followUnit').getAttribute('aria-pressed')==='false'"));
  await tap('#expand');check('展开地图',await b.js("$('mapPanel').classList.contains('focus')"));await key('Escape');check('Esc 收起地图',await b.js("!$('mapPanel').classList.contains('focus')"));
  await tap('.feed.uav');check('切换主画面',await b.js("document.querySelector('.feed.uav').classList.contains('primary')"));
  await tap('.feed.uav');check('放大画面',await b.js("document.querySelector('.feed.uav').classList.contains('max')"));await key('Escape');
  await tap('#wall');check('监控墙',await b.js("document.querySelectorAll('.wall .feed').length===4"));await tap('#wall');check('退出监控墙',await b.js("!$('cameras').classList.contains('wall')"));
  await tap('#feedFit');check('铺满画面',await b.js("$('cameras').classList.contains('fill')"));await tap('#feedFit');
  await tap('#analysis');for(const t of ['vision','dispatch','system','mission']){await tap(`[data-tab=${t}]`);check('分析页 '+t,await b.js("$('insights').textContent.length>80&&!/undefined|NaN/.test($('insights').textContent)"))}
  await until(()=>b.js("!!document.querySelector('.plot .canvas')"),5000);
  const box=await b.js("(()=>{const e=document.querySelector('.plot .canvas');if(!e)return 0;e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return [r.left+r.width*.6,r.top+r.height/2]})()");
  if(box){await b.mouse('mouseMoved',...box);await sleep(900);check('曲线读数',await b.js("(()=>{const o=document.querySelector('.plot output:not([hidden])');return !!o&&/\\d/.test(o.textContent)})()"))}
  await key('Escape');await tap('#guide');check('操作指南',await b.js("$('body').textContent.includes('波纹表示收音状态')"));await key('Escape');
  await tap('#logTabs [data-log=task]');check('日志分类',await b.js("[...document.querySelectorAll('.entry')].every(e=>/task|sensor/.test(e.className))"));await tap('#logTabs [data-log=""]');
  await tap('#filter');check('台账仅看人员',await b.js("$('filter').textContent==='仅看人员'"));await tap('#filter');
  await tap('.top [id=fullscreen]');// 无头浏览器不授予全屏权限，此时应出现文字提示。
  check('全屏，或在浏览器拒绝时给出提示',await until(()=>b.js("!!document.fullscreenElement||$('toasts').textContent.includes('全屏')"),2500));await b.js("document.exitFullscreen?.().catch(()=>{})");await sleep(400);
  await tap('#shutdown');check('结束仿真需要确认',await until(()=>b.js("$('modalTitle').textContent==='结束仿真'")));
  await btn('取消');check('取消后继续运行',(await state()).ready);
},
async orders(){
  check('默认进入三维沙盘',await until(()=>b.js("atlas.mode==='3d'&&atlas.stage.ok&&!atlas.flight"),9000));
  const at=(x,y)=>b.js(`(()=>{const p=atlas.project(${x},${y}),r=$('atlas').getBoundingClientRect();return [p[0]+r.left,p[1]+r.top]})()`);
  const press=async(p,q,{hold=0,button='left'}={})=>{
    const o={button,buttons:button==='right'?2:1,clickCount:1};await b.mouse('mousePressed',...p,o);if(hold)await sleep(hold);
    for(let i=1;i<=5;i++){await b.mouse('mouseMoved',p[0]+(q[0]-p[0])*i/5,p[1]+(q[1]-p[1])*i/5,o);await sleep(30)}
    await sleep(120);await b.mouse('mouseReleased',...q,{button,buttons:0,clickCount:1});await sleep(250);
  };
  const drag=async(p,q,o)=>press(await at(...p),await at(...q),o);
  const go=what=>tap('#orderBox [data-do='+what+']'),shut=()=>hidden('#orderBox'),panel=()=>b.js("$('orderBox').textContent");
  const home=async()=>{await tap('#fit');await until(()=>b.js('!atlas.flight'))};
  const approve=async()=>{await sleep(400);if(!(await hidden('#approval')))await tap('#approve')};
  let yaw=await b.js('atlas.cam[3]');await press([700,300],[800,300],{button:'right'});
  check('右键拖动旋转，不弹出险情面板',await b.js(`Math.abs(atlas.cam[3]-${yaw})>.3`)&&await hidden('#injectBox'));await home();
  yaw=await b.js('atlas.cam[3]');await drag([-14,-23.5],[4,-25]);
  check('拖动底座旋转沙盘',await b.js(`Math.abs(atlas.cam[3]-${yaw})>.3`));await until(()=>b.js('!atlas.inertia'));
  await tap('#turnLeft');await sleep(1800);const turning=await b.js('atlas.orbit&&atlas.cam[3]');await sleep(500);
  check('自动环绕展示',await b.js(`Math.abs(atlas.cam[3]-${turning})>.03&&$('turnLeft').getAttribute('aria-pressed')==='true'`));
  await map(0,0);check('点一下画面停止环绕',await b.js('!atlas.orbit'));await b.js('closeAll()');await home();
  const x=await b.js('atlas.cam[0]');await drag([-10,-3],[-16,-3]);
  check('左键直接拖动仍是平移',await b.js(`Math.abs(atlas.cam[0]-${x})>1`)&&await shut());await home();
  await drag([-14,-14],[-4,-6],{hold:480});
  check('长按拖动弹出核对面板',!(await shut())&&/\d+\.\d × \d+\.\d m/.test(await panel()),await panel());
  check('确认前不下发任何命令',(await state()).devices.every(d=>!d.speed));
  await key('Escape');check('Esc 取消选区',await shut()&&await b.js('!atlas.pendingOrder'));
  await drag([-14,-14],[-4,-6],{hold:480});await go('lens');await sleep(500);
  check('局部放大窗口',await b.js("!$('lens').hidden&&!!atlas.lens&&atlas.lens.cam[2]>2"));await tap('#lensClose');check('关闭局部放大',await b.js('!atlas.lens'));
  await drag([-5,-3],[5,3],{hold:480});await go('muster');
  check('集结时全队出动',await until(async()=>(await state()).devices.every(d=>d.path?.length||d.speed>0)),(await state()).devices.map(d=>d.state));
  await tap('[data-order=pause]');check('全体暂停',await until(async()=>(await state()).devices.every(d=>d.state==='暂停'&&!d.speed)));
  await tap('[data-order=resume]');check('全体继续',await until(async()=>(await state()).devices.every(d=>d.state!=='暂停')));
  await tap('[data-order=pause]');await until(async()=>(await state()).devices.every(d=>!d.speed));await sleep(900);
  const g=dev(await state(),'g1');await drag([g.x,g.y],[-1.5,-3]);
  check('拖动车辆弹出派车面板',/一号车|二号车/.test(await panel()),await panel());
  await go('send');await approve();check('拖动派车生效',await until(async()=>(await state()).devices.some(d=>d.id!=='uav'&&d.speed>0)),(await state()).devices.map(d=>[d.state,d.speed]));
  // 行驶中和暂停的车不会被派去清障，先等派出的车到位
  await until(async()=>(await state()).devices.some(d=>d.id!=='uav'&&d.state==='待命'),15000);
  await op('post',{cmd:{action:'inject',kind:'block',x:0,y:6}});await until(async()=>(await state()).targets.some(t=>t.kind==='block'));await sleep(900);
  const wall=(await state()).targets.find(t=>t.kind==='block');
  await drag([wall.x,wall.y],[wall.x-2.4,wall.y+.2]);check('拖动障碍弹出推移面板',(await panel()).includes('推移'),await panel());
  await go('shove');await approve();
  check('地面车放下推板开始推移',await until(async()=>(await state()).devices.some(d=>d.arm==='推移'),26000),[(await state()).devices.map(d=>[d.state,d.arm,d.x,d.y]),(await state()).logs.slice(-8).map(l=>l.text),await b.js("$('toasts').textContent")]);
  check('障碍被移开并记录实际距离',await until(async()=>{const t=(await state()).targets.find(t=>t.id===wall.id);return t.status==='已移开'&&t.cleared.moved>1&&Math.abs(t.x-wall.x)>1},16000),(await state()).targets.find(t=>t.id===wall.id));
  await op('post',{cmd:{action:'inject',kind:'victim',x:-1.6,y:-11,profile:'silent'}});await until(()=>b.js("S.targets.some(t=>t.id[0]==='V')"));
  await tap('[data-order=patrol]');await btn('确认低空巡逻');await approve();
  check('无人机低空巡逻',await until(async()=>{const d=dev(await state(),'uav');return d.state==='低空巡逻'&&d.z>3&&d.z<9},14000),dev(await state(),'uav'));
  check('观察期无位移的人员提为高优先',await until(async()=>(await state()).targets.some(t=>t.still&&t.priority==='高'),45000),(await state()).targets.map(t=>[t.id,t.status,t.priority]));
  check('界面不推断生命状态',!/昏迷|失去意识|死亡/.test(await b.js("$('rows').textContent+$('logView').textContent")));
  await tap('[data-order=rally]');check('全队救援先列出方案',await b.js("$('body').textContent.includes('参与设备')"));await btn('立即出动');await approve();
  check('全队紧急救援出动',await until(async()=>(await state()).logs.some(l=>l.text.includes('紧急救援'))));
  await drag([-14,-14],[-4,-6],{hold:480});await tap('#estop');await until(async()=>(await state()).estop);await sleep(500);
  check('急停收起面板并锁定命令条',await shut()&&await b.js("[...document.querySelectorAll('#orders button')].every(e=>e.disabled)"));
  await drag([-14,-14],[-4,-6],{hold:480});check('急停时不能框选下令',await shut());
  await b.js("atlas.stage.el.dispatchEvent(new Event('webglcontextlost',{cancelable:true}))");check('三维中断时退回平面影像',await b.js("atlas.mode==='photo'&&$('stage').hidden"));
}};
let crash='';
try{
  await b.go(await op('ticket'));await op('begin');
  check('接入仿真',await until(()=>b.js("typeof S!=='undefined'&&S.ready&&connected&&booted"),9000));await sleep(900);
  await suites[suite]();
}catch(e){crash=e.message;fail++;console.log('中断  '+e.message)}
check('页面无脚本错误',!b.errors.filter(e=>!e.includes('ERR_EMPTY_RESPONSE')).length,b.errors.slice(0,5));
console.log(`${suite}：${pass} 项通过，${fail} 项失败`);
b.close();await op('quit').catch(()=>{});process.exit(fail?1:0);
