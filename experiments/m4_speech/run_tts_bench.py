"""C: isolated offline TTS request to first successful PortAudio write (not acoustic onset)."""
import argparse
import asyncio
import json
import random
import subprocess
import sys
import time
from common import WORK, SEED, Trace, describe, lines
from audio_io import Output
from m4_core import TTS, packet


async def trial(mode, row, device, trace):
    timestamp = {}
    def observe(event, **kw):
        if event == "first_write":
            timestamp["first"] = time.perf_counter_ns()
        if trace:
            trace(event, **kw)
    msg = packet(TTS, session_id=row["id"], target_role="commander", text=row["text"],
                 priority="normal", interrupt_current=False, cancel_only=False)
    player = Output(observe, mode=mode, device=device)
    start = time.perf_counter_ns()
    if trace:
        trace("tts_received", session_id=msg["session_id"], received_ns=start)
    await player.play(msg["text"], msg["session_id"])
    return dict(received_ns=start, first_write_ns=timestamp["first"],
                latency_ms=(timestamp["first"]-start)/1e6)


def abba(prompts):
    order = [(row, rep) for row in prompts for rep in range(1,5)]
    random.Random(SEED).shuffle(order)
    for i,(row,rep) in enumerate(order):
        for mode in (("split","whole") if i%2 else ("whole","split")):
            yield mode,row,rep


async def alternate(prompts,dev,log):
    cold = {"whole":[],"split":[]}
    warm = {"whole":[],"split":[]}
    for i in range(5):
        for mode in (("split","whole") if i%2 else ("whole","split")):
            cmd = [sys.executable,"-B","-X","utf8",__file__,"--play","--cold-child",mode,"--index",str(i)]
            if dev is not None:
                cmd.extend(["--output-device",str(dev)])
            result = json.loads(subprocess.check_output(cmd, text=True, encoding="utf-8"))
            log("C",sid=prompts[i]["id"],mode=mode,cold=True,repeat=1,**result)
            cold[mode].append(result["latency_ms"])
    for mode in warm:
        await trial(mode,prompts[2],dev,None)
    for mode,row,rep in abba(prompts):
        result = await trial(mode,row,dev,log)
        log("C",sid=row["id"],mode=mode,cold=False,repeat=rep,**result)
        warm[mode].append(result["latency_ms"])
    for mode in warm:
        log("summary",mode=mode,cold=describe(cold[mode]),warm=describe(warm[mode]))


async def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--play", action="store_true", required=True)
    p.add_argument("--output-device", type=int)
    p.add_argument("--abba",action="store_true")
    p.add_argument("--cold-child", choices=("whole","split"))
    p.add_argument("--index", type=int, default=0)
    args = p.parse_args()
    prompts = lines("C.csv")
    dev = args.output_device
    if args.cold_child:
        print(json.dumps(await trial(args.cold_child, prompts[args.index], dev, None)))
        return
    log = Trace(WORK, "SAPI", dict(seed=SEED, device=dev, rate=16000, abba=args.abba), "Cabba" if args.abba else "C")
    print(log.path, flush=True)
    if args.abba:
        return await alternate(prompts,dev,log)
    for mode in ("whole","split"):
        cold, warm = [], []
        for i in range(5):
            cmd = [sys.executable,"-B","-X","utf8",__file__,"--play","--cold-child",mode,"--index",str(i)]
            if dev is not None:
                cmd.extend(["--output-device",str(dev)])
            result = json.loads(subprocess.check_output(cmd, text=True, encoding="utf-8"))
            log("C", sid=prompts[i]["id"], mode=mode, cold=True, repeat=1, **result)
            cold.append(result["latency_ms"])
        await trial(mode, prompts[2], dev, None)
        order = [(row, rep) for row in prompts for rep in range(1,5)]
        random.Random(SEED).shuffle(order)
        for row, rep in order:
            result = await trial(mode, row, dev, log)
            log("C", sid=row["id"], mode=mode, cold=False, repeat=rep, **result)
            warm.append(result["latency_ms"])
        log("summary", mode=mode, cold=describe(cold), warm=describe(warm))
    print(log.path)


if __name__ == "__main__":
    asyncio.run(run())
