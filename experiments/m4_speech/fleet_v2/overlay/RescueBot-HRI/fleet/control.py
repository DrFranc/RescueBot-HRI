"""Own one isolated fleet run. No keyboard hooks, raw voice files or recorded camera frames."""
import base64
from collections import deque
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import socket
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid

import win32job
import language
import report
import re
from metrics import Metrics

HERE=Path(__file__).resolve().parent
HOME=HERE.parents[1]
M3=Path(os.environ.get("RESCUEBOT_HAND_PYTHON", HOME/"runtime/gesture/python.exe"))
M4=Path(sys.executable)
ASSETS=Path(os.environ.get("RESCUEBOT_ASSETS_DIR", HOME/"runtime/assets"))
CONTROL={"start","select","goto","pause","resume","return","support","status","prioritize",
         "estop","reset","inject","fault","restore","confirm","reject","reopen","retake",
         "rally","muster","patrol","clear"}
GESTURES={"Open_Palm":"estop","Closed_Fist":"pause","Victory":"resume","Thumb_Down":"return","Thumb_Up":"status"}
LABELS={"estop":"已全局急停","start":"开始搜索","select":"已切换设备","goto":"已下达导航任务",
        "return":"开始返航","pause":"已暂停","resume":"已继续","support":"已派出支援",
        "prioritize":"优先核查未回应人员"}


def wsl(p):
    return "/mnt/"+p.drive[0].lower()+p.as_posix()[2:]


def thread(fn,*args):
    t=threading.Thread(target=fn,args=args,daemon=True)
    t.start()
    return t


INTERVENTIONS={"rally","muster","patrol","clear","start","goto","support","pause","resume","return","prioritize","estop","reset","confirm","reject","reopen","retake"}
EVIDENCE=re.compile(r'[VHF][0-9]{2}-(?:first|close)-[0-9]+[.]jpg')


class Control:
    def __init__(self,run,silent=False):
        self.run=run
        self.metrics=Metrics(run)
        self.evidence_dir=run/"仿真证据"
        self.evidence_dir.mkdir(exist_ok=True)
        self.focus=""
        self.listening=None
        self.voice_stop=None
        self.proposal=None
        self.archive_lock=threading.Lock()
        self.silent=silent
        self.done=threading.Event()
        self.error=""
        self.children={}
        self.writes={}
        self.frames={}
        self.frame_at={}
        self.logs=deque(maxlen=5000)
        self.mutex=threading.RLock()
        self.state=dict(ready=False,mode="正在启动",elapsed=0,coverage=0,devices=[],targets=[],
                        selected="g1",estop=False,can_reset=False)
        self.last_state=0.
        self.pose_update=None
        self.voice="offline"
        self.hand="等待摄像头"
        self.camera_status="静音验证未开启摄像头" if silent else "正在启动本机摄像头"
        self.camera_error=False
        self.report=""
        self.started=time.monotonic()
        self.last_ping=self.left=0.
        self.generation=0
        self.dialog=None
        self.inquiry_target=None
        self.pending={}
        self.bridge=False
        self.hybrid=not silent and os.getenv("RESCUEBOT_ALLOW_CLOUD")=="1" and language.cloud_configured()
        self.local_url=None
        self.warm_after=None
        self.pressure_logged=False
        self.job=win32job.CreateJobObject(None,"Park-"+uuid.uuid4().hex)
        info=win32job.QueryInformationJobObject(self.job,win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"]|=win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.job,win32job.JobObjectExtendedLimitInformation,info)

    def log(self,kind,text):
        r=dict(kind=kind,text=str(text)[:360],time=time.strftime("%H:%M:%S"))
        with self.mutex:
            self.logs.append(r)
            with (self.run/"事件.jsonl").open("a",encoding="utf-8") as f:
                f.write(json.dumps(r,ensure_ascii=False)+"\n")
        print(r['time'],r['text'],flush=True)

    def snapshot(self):
        now=time.monotonic()
        with self.mutex:
            self.expire_proposal()
            data=dict(self.state,metrics=self.metrics.summary(),focus=self.focus,
                      proposal={k:self.proposal[k] for k in ("id","text")} if self.proposal else None)
            data.update(logs=list(self.logs)[-80:],voice=self.voice,camera=now-self.frame_at.get("hand",-100)<2.,
                        gesture=self.hand,camera_status=self.camera_status,
                        backend="Gazebo · ROS 2",report=self.report,hybrid=self.hybrid or bool(self.local_url),
                        local_llm=bool(self.local_url))
        if now-self.last_state>3:data["ready"]=False
        return data

    def archive(self):
        with self.archive_lock:
            with self.mutex:
                if not self.state["devices"]:return None
                events=list(self.logs)
                data=dict(self.state,metrics=self.metrics.summary(full=True))
            result=self.run/"联合搜救报告.html"
            temp=self.run/"report.tmp"
            temp.write_text(report.html(data,events,evidence_dir=self.evidence_dir),encoding="utf-8")
            temp.replace(result)
            self.report=str(result)
            (self.run/"任务快照.json").write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")
            return result

    def spawn(self,name,args,**extra):
        env=dict(os.environ,RESCUEBOT_ASSETS_DIR=str(ASSETS),RESCUEBOT_M4_WINDOWED="1",
                 PYTHONUTF8="1",OMP_NUM_THREADS="2",MKL_NUM_THREADS="2")
        for k in ("RESCUEBOT_API_KEY","OPENAI_API_KEY","RESCUEBOT_MODEL","RESCUEBOT_BASE_URL"):
            env.pop(k,None)
        env.update(extra)
        with (self.run/(name+".log")).open("wb") as log:
            p=subprocess.Popen(list(map(str,args)),cwd=HERE,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                               stderr=log,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        try:win32job.AssignProcessToJobObject(self.job,int(p._handle))
        except Exception:
            p.terminate()
            raise
        self.children[name]=p
        self.writes[name]=threading.Lock()
        thread(self.receive,name,p)

    def local_model(self):
        exe=shutil.which("ollama.exe")
        root=Path(os.getenv("OLLAMA_MODELS") or Path.home()/".ollama/models")
        model=root/"manifests/registry.ollama.ai/library/qwen2.5/0.5b"
        if self.hybrid or not exe or not model.is_file() or os.getenv("RESCUEBOT_NO_LOCAL_LLM")=="1":
            return
        try:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                host="127.0.0.1:"+str(sock.getsockname()[1])
            self.spawn("semantic",[exe,"serve"],OLLAMA_HOST=host,OLLAMA_MODELS=str(root),
                       OLLAMA_NO_CLOUD="1",OLLAMA_MAX_LOADED_MODELS="1",OLLAMA_NUM_PARALLEL="1",
                       OLLAMA_KEEP_ALIVE="2m",OLLAMA_CONTEXT_LENGTH="1024")
            thread(self.warm,host)
        except Exception:
            self.local_url=None
            self.log("alert","本地语义模型未启动，仍可使用常用语音指令")

    def warm(self,host):
        url="http://"+host
        for _ in range(25):
            if self.done.wait(.4) or self.children["semantic"].poll() is not None:return
            try:
                with socket.create_connection(("127.0.0.1",int(host.split(":")[1])),timeout=.5):pass
                break
            except OSError:continue
        # Hardware discovery can take the entire short probe budget on cold boot.
        # Only this background load uses a longer deadline. Commands keep 7 s.
        ready=language.prewarm_local(url,timeout=60)
        if not self.done.is_set() and self.children["semantic"].poll() is None:
            if not ready:
                self.log("alert","未通过本地模型预热检查，保留常用语音指令")
                return
            self.local_url=url
            self.log("system","本地混合语义 · 常用指令直接处理，复杂说法由 Qwen 辅助理解")

    def write(self,name,d):
        p=self.children.get(name)
        if p and p.poll() is None:
            try:
                with self.writes[name]:
                    p.stdin.write((json.dumps(d,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf-8"))
                    p.stdin.flush()
                return True
            except (ValueError,OSError):pass
        return False

    def receive(self,name,p):
        try:
            for line in p.stdout:
                if not line.startswith(b"@"):continue
                try:
                    msg=json.loads(line[1:])
                    self.on(msg)
                except Exception:
                    traceback.print_exc()
        finally:
            if not self.done.is_set():
                if name=="sim":
                    self.error="仿真服务已退出，请查看本次 sim.log 和 gazebo.log。"
                    self.done.set()
                elif name=="speech":
                    self.voice="offline"
                    self.inquiry_error()
                    self.log("alert","语音服务退出，仍可输入文字或使用面板")
                elif name=="semantic":
                    self.local_url=None
                    self.log("alert","辅助模型已离线，常用语音指令仍可使用")
                elif name=="hand":
                    self.hand="摄像头未连接"
                    self.frame_at.pop("hand",None)
                    self.frames.pop("hand",None)
                    if not self.camera_error:
                        self.camera_status="手势进程退出，请查看 hand.log"
                        self.log("alert",self.camera_status)

    def inquiry_error(self):
        with self.mutex:
            if self.dialog is not None:
                self.write("sim",dict(action="answer",target=self.inquiry_target,
                                      session=self.dialog,status="audio_error"))
                self.dialog=None

    def on(self,d):
        k=d["type"]
        if k=="state":
            with self.mutex:
                self.state=d["data"]
                self.last_state=time.monotonic()
                self.metrics.observe(self.state)
                if self.focus and not self.target(self.focus):
                    self.focus=""
                    self.generation+=1
        elif k=="poses":
            self.pose_update=(time.monotonic(),d['data'])
        elif k=="metric":
            self.metrics.event(d["event"],**{key:v for key,v in d.items() if key not in ("event","type")})
        elif k=="evidence":
            if d.get("device") in ("g1","g2","uav") and EVIDENCE.fullmatch(d["file"]):
                image=base64.b64decode(d["jpeg"],validate=True)
                if image.startswith(b"\xff\xd8") and image.endswith(b"\xff\xd9"):
                    (self.evidence_dir/d["file"]).write_bytes(image)
        elif k=="log":
            self.log(d["kind"],d["text"])
        elif k=="hand_status":
            self.camera_status=d["text"]
        elif k in ("frame","hand"):
            name=d.get("device","hand")
            first=name not in self.frame_at
            self.frames[name]=base64.b64decode(d["jpeg"])
            self.frame_at[name]=time.monotonic()
            if k=="hand":
                if first:
                    self.log("system","本机摄像头已连接，手势识别已就绪")
                    self.camera_status="手势画面中断，等待恢复"
                self.hand=d["gesture"]
                if d.get("event") in GESTURES and self.state["ready"]:
                    self.log("sensor","手势 · "+self.hand)
                    thread(self.gesture,dict(action=GESTURES[d["event"]],device=self.state["selected"]),d.get("captured"))
        elif k=="result":
            waiter=self.pending.get(d['request'])
            if waiter:waiter.put((d["ok"],d["text"]))
        elif k=="online":
            self.bridge=True
            self.log("system","三路仿真图像和两路雷达已上线")
        elif k=="voice":
            self.voice=d["phase"]
            if self.voice=="error" and self.listening is not None:
                self.measured_asr(False)
            if d.get("text"):self.log("voice",d["text"])
        elif k=="heard":
            context=self.listening
            self.measured_asr(True)
            if context is not None:thread(self.utterance,d["text"],True,context)
        elif k=="error":
            if d.get("source")=="hand":
                self.camera_error=True
                self.camera_status=d["text"].removeprefix("手势识别不可用。")[:48]
            self.log("alert",d["text"])
        elif k=="inquiry":
            self.generation+=1
            self.listening=None
            self.inquiry_target=d["target"]
            self.dialog=d["session"]
            if not self.write("speech",dict(d,action="inquiry")):self.inquiry_error()
        elif k=="answer":
            if d["session"]==self.dialog and d.get("target")==self.inquiry_target:
                self.write("sim",dict(d,action="answer"))
                self.dialog=None
        elif k=="cancel":
            self.generation+=1
            self.listening=None
            self.dialog=None
            self.write("speech",dict(action="cancel"))
        elif k=="archive":
            thread(self.archive)

    def gesture(self,cmd,captured):
        self.post(cmd,channel="gesture")
        if captured is not None:self.metrics.event("gesture",ms=round(1000*(time.perf_counter()-captured),2))

    def measured_asr(self,ok):
        delay=None if self.voice_stop is None else round(1000*(time.monotonic()-self.voice_stop),2)
        self.metrics.event("speech",ok=ok,ms=delay)
        self.voice_stop=self.listening=None

    def target(self,sid):
        return next((t for t in self.state["targets"] if t["id"]==sid and not t.get("rejected")
                     and t["kind"] in ("victim","signal")),None)

    def context(self,d):
        focus=d.get("focus",self.focus)
        ids=[t["id"] for t in self.state["targets"] if self.target(t["id"])]
        return self.generation,self.state["selected"],ids,focus

    def expire_proposal(self):
        p=self.proposal
        if p and (self.generation!=p["gen"] or time.monotonic()>p["until"] or self.state["estop"]):
            self.proposal=None

    def guard_key(self,d):
        dev=d.get("device") or self.state["selected"]
        targets=(d.get("target"),)
        team=self.team(d)
        rows=[(u["id"],u["target"],u["state"],u["task"]) for u in self.state["devices"]
              if (u["id"] in team if team else dev in ("all",u["id"]) or u["id"]==d.get("peer"))]
        return rows,[(t["id"],t["status"],t.get("assigned"),t.get("rejected"))
                     for t in self.state["targets"] if t["id"] in targets]

    @staticmethod
    def team(d):
        if d["action"] in ("rally","muster"):return str(d.get("units") or "g1,g2,uav").split(",")
        if d["action"]=="patrol":return ["uav"]
        if d["action"]=="clear":return [d["device"]] if d.get("device") else ["g1","g2"]
        return []

    def unified(self,d,channel):
        """统一命令会打断核查或清障时，同样需要人工确认。询问、留守与支援不会被打断。"""
        key=self.guard_key(d)
        risky=[r for r in key[0] if r[2] in ("核查","清障") or r[1] and r[2]=="暂停"]
        if not risky and channel not in ('speech','text'):return
        what={"rally":"执行紧急救援","muster":"前往集结点","patrol":"低空巡逻","clear":"清障 "+str(d.get("target",""))}[d["action"]]
        names={"g1":"一号车","g2":"二号车","uav":"无人机"}
        if d["action"]=="muster":what+=f" ({d.get('x')}, {d.get('y')})"
        if d.get("zone"):what+=d["zone"]+"区"
        who="、".join(names.get(r[0],"设备") for r in key[0])
        if d["action"]=="clear" and not d.get("device"):who="一台可用地面车"
        warning=("可能中断 "+"、".join(r[3] for r in risky)+"。") if risky else ""
        text=warning+"确认让"+who+what+"？"
        self.proposal=dict(id=uuid.uuid4().hex,text=text,gen=self.generation,until=time.monotonic()+20,
                           key=key,command=d.copy(),channel=channel)
        return text

    def confirmation(self,d,channel):
        a=d["action"]
        if a in ("rally","muster","patrol","clear"):return self.unified(d,channel)
        if a not in ("goto","support","return","start"):return
        key=self.guard_key(d)
        rows=key[0]
        risky=[r for r in rows if r[2] in ("核查","清障","重拍","留守","取物资","询问","支援")
               or r[1] and r[2]=="暂停"]
        if a=="start" or (a=="return" and channel=="panel"):return
        device=d.get("device") or self.state["selected"]
        transfer=a=="goto" and any(status=="核查中" and assigned not in (device,"",None)
                                   for _,status,assigned,_ in key[1]) and device!="uav"
        if not risky and not transfer and not (channel in ("text","speech") and a in ("support","return")):return
        names={"g1":"一号车","g2":"二号车","uav":"无人机","all":"全体设备"}
        desc={"goto":"前往","support":"支援","return":"返航"}[a]
        target=d.get("target") or d.get("zone") or names.get(d.get("peer"),"")
        if a=="goto" and not target:target="地图选点"
        label="、".join([r[3] for r in risky]+(["另一台车的核查任务"] if transfer else []))
        text=(("可能中断 "+label+"。") if label else "")+"确认让"+names.get(device,"设备")+desc+" "+target+"？"
        self.proposal=dict(id=uuid.uuid4().hex,text=text,gen=self.generation,until=time.monotonic()+20,
                           key=key,command=d.copy(),channel=channel)
        return text

    def utterance(self,text,spoken=False,context=None):
        if not isinstance(text,str) or not text.strip() or len(text)>300:return False,"请说一条简短的命令"
        self.log("voice",("语音识别" if spoken else "文字指令")+" · "+text)
        gen,selected,ids,focus=context if context is not None else self.context({})
        cmd=language.parse(text,selected=selected,targets=ids,focus=focus,
                           allow_cloud=self.hybrid,local_url=self.local_url)
        act=cmd["action"]
        if act=="clarify":
            ok,result=False,cmd["message"]
            self.log("voice",result)
        elif act not in CONTROL or act in ("reset","inject","fault","restore","confirm","reject","reopen","retake"):
            return False,"该操作请从面板发出"
        elif (gen!=self.generation or selected!=self.state["selected"] or focus!=self.focus) and act!="estop":
            self.log("voice","任务状态已变化，已丢弃过期口令")
            return False,"已丢弃过期口令"
        else:
            ok,result=self.post(cmd,channel="speech" if spoken else "text",generation=gen)
            if result=="已受理":result=LABELS.get(act,result)
        if self.dialog is None and act!="estop" and self.voice in ("ready","error"):
            self.write("speech",dict(action="speak",text=result))
        return ok,result

    def post(self,d,channel="panel",generation=None,approved=False):
        if not isinstance(d,dict) or not isinstance(d.get("action"),str):return False,"缺少操作"
        a=d["action"]
        if a=="leave":
            self.left=time.monotonic()
            return True,""
        if a=="shutdown" and d.get("confirm") is True:
            self.done.set()
            return True,"本次演练已结束"
        if a=="report":
            path=self.archive()
            return (True,"已写入 "+str(path)) if path else (False,"等待仿真就绪")
        if a=="overview":
            if not self.bridge:return False,"请先等待 Gazebo 启动"
            (self.run/"overview").touch()
            return True,"已请求打开 Gazebo 三维窗口"
        if a=="focus":
            with self.mutex:
                sid=d.get("target","")
                if sid and not self.target(sid):return False,"请选择台账中的有效人员或求救信号"
                if self.focus!=sid:
                    self.focus=sid
                    self.generation+=1
                return True,""
        if a=="approve":
            with self.mutex:
                self.expire_proposal()
                p=self.proposal
                if not p or p["id"]!=d.get("id"):return False,"确认已过期，请重新指挥"
                self.proposal=None
                if d.get("confirm") is not True:return True,"已取消"
                if self.guard_key(p["command"])!=p["key"]:return False,"设备或目标状态已改变，请重新指挥"
            return self.post(p["command"],channel=p["channel"],generation=p["gen"],approved=True)
        if a=="text":return self.utterance(d.get("text"),context=self.context(d))
        if a=="voice":
            with self.mutex:
                if self.state["estop"] or self.dialog is not None:return False,"急停或自动询问期间暂停收音"
                if self.voice=="recording":cmd,next_phase="stop","processing"
                elif self.voice in ("ready","error"):cmd,next_phase="start","starting"
                else:return False,"请等待语音服务就绪"
                if cmd=="start":
                    self.listening=self.context(d)
                    self.voice_stop=None
                else:self.voice_stop=time.monotonic()
                self.voice=next_phase
                if self.write("speech",dict(action=cmd)):return True,""
                self.voice="offline"
                return False,"语音服务不可用"
        if a not in CONTROL:return False,"不支持该操作"
        if not self.bridge:return False,"正在连接仿真"
        if any(not isinstance(v,(str,int,float,bool,type(None))) for v in d.values()):return False,"参数异常"
        with self.mutex:
            if generation is not None and self.generation!=generation and a!="estop":
                return False,"任务已改变，口令失效"
            if a=="clear" and not any(t["kind"]=="block" and t["id"]==d.get("target")
                                      and not t.get("rejected") for t in self.state["targets"]):
                return False,"请选择台账中的坍塌障碍"
            if not approved and not self.state["estop"]:
                prompt=self.confirmation(d,channel)
                if prompt:return True,prompt
            if a in INTERVENTIONS or a in ("select","fault","restore"):
                self.generation+=1
                self.proposal=None
            if a=="estop":
                self.listening=None
                self.write("speech",dict(action="cancel"))
            rid=uuid.uuid4().hex
            waiter=self.pending[rid]=queue.Queue()
            issued=time.monotonic()
            if not self.write("sim",dict(d,request=rid)):
                self.pending.pop(rid,None)
                return False,"仿真连接中断"
        try:
            ok,msg=waiter.get(timeout=4)
            self.metrics.event("rtt",ms=round((time.monotonic()-issued)*1000,2))
            if ok and a in INTERVENTIONS:
                self.metrics.event("intervention",action=a,channel=channel,device=d.get("device"),
                                   target=d.get("target"))
            return ok,msg
        except queue.Empty:
            return False,"未收到回执，请核对设备情况"
        finally:
            self.pending.pop(rid,None)

    def start(self):
        (self.run/"owner").touch()
        self.log("system","正在装载工业园、两台地面车和无人机")
        self.spawn("sim",["wsl.exe","-d",os.environ.get("RESCUEBOT_WSL_DISTRO","RescueBot-Team-2204"),"-u","root","--exec","bash",
                          wsl(HERE/"start.sh"),wsl(self.run)])
        self.spawn("speech",[M4,"-X","utf8","-u","-B",HERE/"speech_worker.py",*(["--silent-test"] if self.silent else [])])
        if self.silent:self.log("system","无设备验证模式 · 不采集人像和声音")
        else:self.spawn("hand",[M3,"-X","utf8","-u","-B",HERE/"hand_worker.py"])

    def monitor(self):
        last=0
        semantic_started=False
        while not self.done.wait(.2):
            now=time.monotonic()
            # Let ROS, ASR and the camera finish their initial allocations
            # before starting optional inference. Rules stay available.
            if self.state.get("ready") and not semantic_started:
                if self.warm_after is None:self.warm_after=now+4.
                if now>=self.warm_after and (self.voice in ("ready","error") or now-self.started>35):
                    usage=self.metrics.summary().get("ram")
                    if usage is not None and usage>92 and not self.pressure_logged:
                        self.pressure_logged=True
                        self.log("alert","整机内存占用超过 92%，建议关闭闲置应用。可在任务分析查看资源曲线")
                    if usage is None or usage<98:
                        semantic_started=True
                        self.local_model()
                    else:
                        self.warm_after=now+5
                        if now-self.started>75:
                            semantic_started=True
                            self.log("alert","整机内存余量不足，暂不加载辅助模型，仍可使用规则语音和文字指挥")
            if now-last>1:
                (self.run/"owner").touch()
                last=now
            if self.left and now-self.left>2 or self.last_ping and now-self.last_ping>22:
                break
            if not self.last_ping and now-self.started>80:
                self.error="未检测到指挥大屏，请检查 Edge 浏览器是否可用。"
                break
            if not self.bridge and now-self.started>125:
                self.error="仿真启动超时，请检查本轮 sim.log。"
                break
            if self.bridge and self.last_state and now-self.last_state>10:
                self.error="仿真数据超时，已结束本次演练。"
                break

    def stop(self):
        self.done.set()
        self.log("system","本轮结束，正在退出仿真并释放设备")
        for name in ("hand","speech","sim"):
            self.write(name,dict(action="shutdown"))
        (self.run/"stop").touch()
        try:
            self.archive()
            for name,p in self.children.items():
                if name=="semantic":continue
                try:p.wait(timeout=8)
                except subprocess.TimeoutExpired:pass
        finally:self.job.Close()
