"""B: 100 ms wall-clock replay. Keep short tails and label censored observations."""
import argparse
import csv
import time
from pathlib import Path
from common import REC, WORK, Trace, required, require_assets, lines, describe, sha
from audio_io import load_wav
from asr_engine import Engine, CommandStream


def replay(engine, x, end_ms, *, state=False):
    stream = CommandStream(engine, end_ms)
    finals = []
    t0 = time.perf_counter_ns()
    for i in range(0, len(x), 1600):
        block = x[i:i+1600]
        due = t0 + min(len(x),i+1600)*62500
        time.sleep(max(0., (due-time.perf_counter_ns())/1e9))
        for rec, stamp, endpoint in stream.push(block):
            rec.payload("bench-vad")
            finals.append(dict(ms=(stamp-t0)/1e6, endpoint_ms=endpoint,
                               status=rec.status, confidence=rec.confidence, raw="".join(rec.segments)))
    if state:
        return finals, stream.start is not None
    return finals


def classify_v2(finals, end, p0, p1, tail, setting, pending):
    at_pause = any(p0 <= f["endpoint_ms"] <= p1 for f in finals)
    # A final ending in the pause does not cover the second clause.
    complete = any(f["endpoint_ms"] > p1 for f in finals)
    if complete:
        outcome = "complete"
    elif pending or tail < setting+1000:
        outcome = "censored"
    else:
        outcome = "missed"
    return dict(pause_split=at_pause, pending=pending, outcome=outcome,
                latency_ms=finals[-1]["ms"]-end if complete else None)


def classify(finals, end, pause_start, pause_end, tail):
    cuts = [f["endpoint_ms"] for f in finals[:-1]]
    return dict(split=len(finals)>1, missed=not finals, short_tail=tail<1200,
                pause_split=any(pause_start<=v<=pause_end for v in cuts),
                cutpoints_ms=cuts, latency_ms=finals[-1]["ms"]-end if finals else None)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cpu")
    p.add_argument("--ends", type=Path, default=REC/"ends.csv",
                   help="Independent, versioned annotation CSV for these recordings")
    p.add_argument("--v2", action="store_true", help="Use the WAVs next to B-v2 ends.csv")
    args = p.parse_args()
    base = args.ends.parent if args.v2 else REC
    require_assets()
    script = lines("B.csv")
    required([base/(r["id"]+".wav") for r in script] + [args.ends])
    with args.ends.open(encoding="utf-8-sig") as f:
        ends = {r["id"]:r for r in csv.DictReader(f)}
    if list(ends) != [r["id"] for r in script]:
        raise SystemExit("请标齐 B01–B20 的真实语音末端")
    log = Trace(WORK, args.device, dict(conditions=[300,800], ends_hash=sha(args.ends), folder=base.name), "Bv2" if args.v2 else "B")
    print(log.path,flush=True)
    engine = Engine(args.device, log)
    stats = {300:[], 800:[]}
    for i, row in enumerate(script):
        sid = row["id"]
        path = base/(sid+".wav")
        x = load_wav(path)
        marks = ends[sid]
        if args.v2 and (marks["version"]!="B-v2" or marks["sha256"]!=sha(path)):
            raise ValueError(sid)
        end = float(marks.get("reviewed_end_ms") or marks["end_ms"])
        if not 0 < end <= len(x)/16:
            raise ValueError(f"{sid}: reference outside recording")
        p0, p1 = (float(marks.get(k) or -1) for k in ("pause_start_ms","pause_end_ms"))
        tail = len(x)/16-end
        for setting in ([300,800] if i%2 else [800,300]):
            if args.v2:
                finals,pending = replay(engine,x,setting,state=True)
                flags = classify_v2(finals,end,p0,p1,tail,setting,pending)
            else:
                finals = replay(engine,x,setting)
                flags = classify(finals,end,p0,p1,tail)
            sample = dict(sid=sid, vad_end_ms=setting, audio_hash=sha(path), end_ms=end,
                          energy_ms=float(marks["end_ms"]), tail_ms=tail, pause_ms=p1-p0,
                          finals=finals, **flags)
            log("B", **sample)
            print(sid, setting, len(finals), sample["latency_ms"], flush=True)
            stats[setting].append(sample)
    if args.v2:
        return
    for setting, samples in stats.items():
        for subset, part in [("all", samples), ("tail_ge_1200", [r for r in samples if not r["short_tail"]]),
                             ("pause_in_range", [r for r in samples if 300 <= r["pause_ms"] <= 1000])]:
            if part:
                log("summary", vad_end_ms=setting, subset=subset, n=len(part),
                    split_rate=sum(r["split"] for r in part)/len(part),
                    split_at_pause=sum(r["pause_split"] for r in part),
                    missed=sum(r["missed"] for r in part),
                    latency=describe([r["latency_ms"] for r in part if not r["missed"]]))
    print(log.path)


if __name__ == "__main__":
    main()
