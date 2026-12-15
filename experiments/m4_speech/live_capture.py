"""Local Windows rehearsal. The optional second socket subscribes only, with a field allowlist."""
import argparse
from urllib.parse import urlsplit
import asyncio
from datetime import datetime, timedelta, timezone
import json
import sys
import time
import sounddevice as sd
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from common import ASSETS, Trace
from asr_engine import Engine
import audio_io
from audio_io import Output
from config import SAMPLE_RATE
from host_app.m4_speech import main as m4
from m6_arbitrator.arbitrator_core import ESTOP_VOICE_KEYWORDS
from preflight import run as preflight

TOPICS = {
    "/hri/victim_audio_req": ("session_id","target_id","ts_ms"),
    "/hri/asr_text": ("session_id","target_id","ts_ms","source_role","is_final","audio_status"),
    "/hri/task_cmd": ("trace_id","action","source_role","validated","ts_ms"),
    "/system/state": ("state","prev_state","active_target_id","estop_locked","estop_reason","ts_ms"),
}
KST = timezone(timedelta(hours=9))


def sanitize(topic,msg):
    data={k:msg[k] for k in TOPICS[topic] if k in msg}
    if topic=="/hri/task_cmd":
        params=msg.get("params",{})
        data["params"]={k:params[k] for k in ("target_id","interaction_state") if k in params}
    if topic=="/hri/asr_text":
        data["voice_estop"]=(msg.get("source_role")=="commander" and msg.get("is_final") is True
            and msg.get("audio_status")=="ok" and any(k in str(msg.get("text","")).lower()
                                                       for k in ESTOP_VOICE_KEYWORDS))
    return data


async def observe_once(url,path):
    async with connect(url,proxy=None,compression=None,open_timeout=5) as ws:
        for topic in TOPICS:
            await ws.send(json.dumps(dict(op="subscribe",topic=topic,type="std_msgs/msg/String")))
        print("Observer ready",path,flush=True)
        with path.open("a",encoding="utf8") as f:
            async for packet in ws:
                now=time.time_ns()//1_000_000
                try:
                    frame=json.loads(packet)
                    if frame.get("op")!="publish" or frame.get("topic") not in TOPICS:
                        continue
                    topic=frame["topic"]
                    payload=sanitize(topic,json.loads(frame["msg"]["data"]))
                except (ValueError,KeyError,TypeError,AttributeError):
                    print("Observer skipped invalid packet",file=sys.stderr)
                    continue
                print(json.dumps(dict(topic=topic,payload=payload,observed_ms=now)),file=f,flush=True)


async def observer(url,path):
    while True:
        try:
            await observe_once(url,path)
        except (OSError,WebSocketException,EOFError) as exc:
            print("Observer unavailable:",type(exc).__name__,file=sys.stderr)
        await asyncio.sleep(1)


def select_device(devices,apis,direction,default,name):
    usable=[d for d in devices if d["max_"+direction+"_channels"]>0]
    if not name:
        name=next((d["name"] for d in usable if d["index"]==default),"")
    exact=[d for d in usable if d["name"].casefold()==name.casefold()]
    choices=exact or [d for d in usable if name and name.casefold() in d["name"].casefold()]
    if len({d["name"] for d in choices})!=1:
        raise ValueError(f"{direction} cannot uniquely match {name!r}. Choose -InputName or -OutputName from list.")
    preferred="WASAPI" if direction=="output" else "MME"
    ranked=[d for d in choices if preferred in apis[d["hostapi"]]["name"]] or choices
    if len(ranked)>1 and not any(d["index"]==default for d in ranked):
        raise ValueError(f"Ambiguous {direction} endpoint: {name}")
    return next((d["index"] for d in ranked if d["index"]==default),ranked[0]["index"])


DEFAULT_URL="ws://127.0.0.1:9090"


def bridge_url(value):
    url=urlsplit(value)
    if (url.scheme not in ("ws","wss") or not url.hostname or url.port==0
            or url.username is not None or url.query or url.fragment or "\\" in value
            or any(c.isspace() for c in value)):
        raise ValueError("Use a rosbridge URL such as ws://127.0.0.1:9090 without credentials or query.")
    return value


def flags(dry,duplex,mic,spk,folder,url=DEFAULT_URL):
    args=["--url",bridge_url(url),"--duplex",duplex,"--tts-mode","split","--vad-end-ms","800","--log-dir",str(folder)]
    if dry:
        args+=["--dry-run","--no-mic"]
    else:
        args+=["--bridge","--heartbeat","--input-device",str(mic),"--output-device",str(spk)]
    return m4.parse_args(args)


def select_case(case,root,log):
    if case=="normal":
        return ASSETS/"victim_audio","ok"
    if case=="missing":
        p=root/"empty"
        p.mkdir(parents=True,exist_ok=True)
        if any(p.iterdir()):
            raise ValueError("Expected an empty missing-audio fixture")
        return p,"timeout_no_response"
    if case!="lowsnr":
        raise ValueError(case)
    from rehearse import prepare_demo
    _,base,status=next(r for r in prepare_demo(root,log) if r[0]=="lowsnr")
    return base/"victim_audio",status


async def launch(options):
    for name in ("SenseVoiceSmall","speech_fsmn_vad_zh-cn-16k-common-pytorch"):
        if not (ASSETS/"models"/name/"model.pt").is_file():
            raise FileNotFoundError(name)
    for target in ("V01","V02"):
        if not (ASSETS/"victim_audio"/(target+".wav")).is_file():
            raise FileNotFoundError(target+".wav")
    print("Python",sys.version.split()[0],"assets",ASSETS,flush=True)
    log=Trace(ASSETS/"m4_logs","cpu",dict(rehearsal=True,dry_run=options.dry_run),"preflight")
    print("Preflight",log.path,flush=True)
    engine=Engine("cpu",log)
    prompt=await Output(log).prewarm()
    if not preflight(engine,log,prompt*1000/SAMPLE_RATE):
        raise SystemExit("Preflight failed")
    mic=spk=None
    if not options.dry_run:
        devs,apis=sd.query_devices(),sd.query_hostapis()
        print(devs,flush=True)
        mic=select_device(devs,apis,"input",sd.default.device[0],options.input_name)
        spk=select_device(devs,apis,"output",sd.default.device[1],options.output_name)
        print("Input",mic,devs[mic]["name"],"Output",spk,devs[spk]["name"],flush=True)
        sd.check_input_settings(device=mic,channels=1,samplerate=SAMPLE_RATE,dtype="float32")
        sd.check_output_settings(device=spk,channels=1,samplerate=SAMPLE_RATE,dtype="float32",
                                 **Output(log,device=spk).device_settings)
    folder=ASSETS/"m4_live"/datetime.now(KST).strftime("%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True)
    print("M4 logs",folder,flush=True)
    args=flags(options.dry_run,options.duplex,mic,spk,folder,options.url)
    print("Rosbridge",args.url,"connect",not args.dry_run,flush=True)
    args.rehearsal_case = options.case
    samples,expected=select_case(options.case,folder/"fixtures",log)
    print("Case",options.case,"samples",samples,flush=True)
    # Only this launcher process uses the isolated fixture folder. Models stay loaded.
    previous=audio_io.VICTIM
    try:
        audio_io.VICTIM=samples
        await capture(args,engine,folder,expected)
    finally:
        audio_io.VICTIM=previous


async def capture(args,engine,folder,expected):
    if args.dry_run:
        # main.inputs(None) calls interfaces.mock_publisher.make_messages.
        results=[]
        async def status_only(topic,msg):
            results.append((msg["source_role"],msg["audio_status"]))
        await m4.run(args,prepared_engine=engine,send=status_only)
        if results!=[("victim_sim",expected)]:
            raise RuntimeError(f"Unexpected dry-run output {results}")
        print("PASS mock_publisher dry-run",results,"ROS=False mic=False speaker=False")
        return
    monitor=asyncio.create_task(observer(args.url,folder/"observer.jsonl"))
    try:
        await m4.run(args,prepared_engine=engine)
    finally:
        monitor.cancel()
        await asyncio.gather(monitor,return_exceptions=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--duplex",choices=["half","ptt"],default="half")
    p.add_argument("--dry-run",action="store_true")
    p.add_argument("--case",choices=("normal","missing","lowsnr"),default="normal")
    p.add_argument("--url","-Url",type=bridge_url,default=DEFAULT_URL)
    p.add_argument("--input-name",default="")
    p.add_argument("--output-name",default="")
    try:
        asyncio.run(launch(p.parse_args()))
    except KeyboardInterrupt:
        print("Rehearsal stopped. Run summarize_live.py.")
