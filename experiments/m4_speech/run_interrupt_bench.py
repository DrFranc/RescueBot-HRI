"""D: real playback interruption and local echo tests. No network or robot connection."""
import argparse
import asyncio
import random
import time
import numpy as np
from common import WORK, NOISE, SEED, Trace, describe, lines, required
from asr_engine import Engine, CommandStream
from audio_io import Output, load_wav, microphone
from m4_core import packet, TTS
from host_app.m4_speech.main import App
from m6_arbitrator.arbitrator_core import ESTOP_VOICE_KEYWORDS


def message(sid, text, kind):
    return packet(TTS, session_id=sid, target_role="commander", text=text,
                  priority="estop" if kind == "estop" else "normal",
                  interrupt_current=kind in ("estop","interrupt_current"),
                  cancel_only=kind == "cancel_only")


async def interrupt(args, log, prompts):
    rng = random.Random(SEED)
    loop = asyncio.get_running_loop()
    start = asyncio.Event()
    stamps = {}
    def observe(event, **kw):
        if kw.get("label") == "original":
            if event == "first_write":
                loop.call_soon_threadsafe(start.set)
            if event == "play_stop":
                stamps["stop"] = time.perf_counter_ns()
                stamps["interrupted"] = kw["interrupted"]
        log(event, **kw)
    output = Output(observe, device=args.output_device)
    app = App(None, output, observe)
    async with asyncio.TaskGroup() as group:
        speaker = group.create_task(app.speaker())
        try:
            for kind, text in [("cancel_only",""),("interrupt_current","收到。"),("estop",prompts[1]["text"])]:
                latencies = []
                for i in range(20):
                    stamps.clear()
                    start.clear()
                    app.receive(TTS, message("original", prompts[0]["text"], "normal"))
                    await asyncio.wait_for(start.wait(), 15)
                    delay = rng.uniform(.35, 1.8)
                    await asyncio.sleep(delay)
                    msg = message("replacement", text, kind)
                    stamp = time.perf_counter_ns()
                    app.receive(TTS, msg)
                    await asyncio.wait_for(app.drain(), 30)
                    valid = stamps.get("interrupted") and stamps["stop"] >= stamp
                    latency = (stamps["stop"]-stamp)/1e6 if valid else None
                    log("D", kind=kind, trial=i+1, scheduled_after_ms=delay*1000,
                        injected_ns=stamp, stopped_ns=stamps.get("stop"), latency_ms=latency,
                        interrupted=bool(valid))
                    if valid:
                        latencies.append(latency)
                log("summary", kind=kind, failures=20-len(latencies), **describe(latencies))
        finally:
            speaker.cancel()
            await app.close()


async def echo(args, log, prompts):
    required([NOISE/"machine.wav"])
    noise = load_wav(NOISE/"machine.wav")
    signal = np.resize(noise, 60*16000)
    engine = Engine(args.device, log)
    for duplex in ("half","full"):
        for kind, audio, n in (("estop",prompts[1]["text"],10),
                               ("question",prompts[0]["text"],10),("noise60",signal,1)):
            events = []
            output = Output(log, device=args.output_device)
            stream = CommandStream(engine,800)
            async def receive(rec, barge):
                msg = rec.payload("echo-only", barge=barge)
                estop = msg["audio_status"] == "ok" and any(
                    k in msg["text"].lower() for k in ESTOP_VOICE_KEYWORDS)
                events.append((msg["audio_status"]=="ok",estop))
                log("echo_final", mode=duplex, condition=kind, accepted=events[-1][0], estop=estop)
            def would_barge():
                # Keep the stimulus fixed even if speech is detected. No motion command is sent.
                log("echo_would_barge", mode=duplex, condition=kind)
            async with asyncio.TaskGroup() as group:
                mic = group.create_task(microphone(stream,output,duplex,receive,would_barge,log,args.input_device))
                try:
                    await asyncio.sleep(.6)
                    for i in range(n):
                        await output.play(audio, f"{duplex}-{kind}-{i}")
                        await asyncio.sleep(1.6)
                finally:
                    mic.cancel()
            log("echo", mode=duplex, condition=kind, presentations=n, finals=len(events),
                false_triggers=sum(x[0] for x in events), false_estop=sum(x[1] for x in events))


async def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--play", action="store_true", required=True)
    p.add_argument("--echo-mic", action="store_true", help="only run echo after interactive consent")
    p.add_argument("--input-device", type=int)
    p.add_argument("--output-device", type=int)
    p.add_argument("--device", default="cpu")
    args = p.parse_args()
    if args.echo_mic:
        required([NOISE/"machine.wav"])
        input("安静房间内将外放并开启麦克风约 8 分钟。确认音量合适、所有在场者同意后按回车。Ctrl+C 退出。")
    prompts = lines("C.csv")
    log = Trace(WORK,args.device,dict(seed=SEED,**vars(args)), "echo" if args.echo_mic else "D")
    print(log.path, flush=True)
    if args.echo_mic:
        await echo(args, log, prompts)
    else:
        await interrupt(args, log, prompts)


if __name__ == "__main__":
    asyncio.run(run())
