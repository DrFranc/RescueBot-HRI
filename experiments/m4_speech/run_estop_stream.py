"""Replay handset audio through the production VAD, without opening a microphone."""
import json
import sys
import numpy as np
from common import ASSETS, HERE, NOISE, SEED, WORK, Trace, sha
from ingest_takes import decode, extract, offline_entry, unique
from asr_engine import CommandStream, Engine, estimate_snr
from audio_io import load_wav
from config import LOW_SNR_DB
from mix_noise import mix
from m6_arbitrator.arbitrator_core import ESTOP_VOICE_KEYWORDS

STOP = {"A22","A24","A25","A26","A27"}
RAW = ASSETS / "m4_raw"
REVIEW = RAW / "reviewed_20261215_v2.json"


def load_take(review, i):
    path = unique(RAW, i)
    if sha(path) != review["hashes"][str(i)]:
        raise ValueError(path.name)
    return decode(path)[0]


def natural(marks, sid):
    seq = sorted((r for r in marks if r["source"] == 1), key=lambda r:r["voice"])
    i = next(j for j,r in enumerate(seq) if r["sid"] == sid)
    start, end = seq[i-1]["voice"][1]+.3, seq[i+1]["voice"][0]-.3
    if not 0 < i < len(seq)-1 or not start <= seq[i]["voice"][0] < seq[i]["voice"][1] <= end:
        raise ValueError(sid)
    return start,end


def rolling_db(x, start, end):
    if start < 8000:
        return None
    return estimate_snr(x[start-8000:end], [(8000,8000+end-start)])


def hit(status, text):
    return status == "ok" and any(k in text.lower() for k in ESTOP_VOICE_KEYWORDS)


def replay(engine, x):
    # The two rules share the very same ASR outputs and VAD boundaries.
    stream = CommandStream(engine, 800)
    start, intervals, finals = None, [], []
    def trace(event, **kw):
        nonlocal start
        if event == "vad_end":
            for a,b in kw["intervals"]:
                if a >= 0:
                    start = a
                if b >= 0 and start is not None:
                    intervals.append((start,b))
                    start = None
    engine.log = trace
    for i in range(0,len(x),1600):
        for rec,_,endpoint in stream.push(x[i:i+1600]):
            a,b = intervals[len(finals)]
            assert endpoint == b
            db = rolling_db(x, int(a*16), min(len(x),int(b*16)))
            raw = "".join(rec.segments)
            status = "ok" if db is not None and db >= LOW_SNR_DB and raw.strip() else "low_snr_rejected"
            finals.append(dict(vad_ms=[a,b], raw_text=raw, snr_db=rec.snr_db, status=rec.status,
                               hit=hit(rec.status, raw), rolling_db=db, rolling_status=status,
                               rolling_hit=hit(status, raw)))
    return finals,start


def run():
    review = json.loads(REVIEW.read_text(encoding="utf8"))
    src = load_take(review,1)
    noise = load_wav(NOISE/"machine.wav")
    rng = np.random.default_rng(SEED)
    trace = Trace(WORK,"cpu",dict(review_sha=sha(REVIEW), seed=SEED, end_ms=800,
                  threshold=LOW_SNR_DB, machine_sha=sha(NOISE/"machine.wav")), "estop")
    print(trace.path,flush=True)
    engine = Engine()
    if "--continuous" in sys.argv:
        lo = natural(review["marks"],"A19")[0]
        hi = natural(review["marks"],"A30")[1]
        finals,pending = replay(engine,extract(src,(lo,hi)))
        trace("continuous",bounds_s=[lo,hi],finals=finals,pending_ms=pending)
        for f in finals:
            begin,end = [lo+t/1000 for t in f["vad_ms"]]
            f["ids"] = [r["sid"] for r in review["marks"] if r["source"]==1 and
                        r["voice"][0]<end and r["voice"][1]>begin]
            del f["raw_text"]
            print(f)
        dest = HERE/"results"/"estop_continuous.json"
        dest.write_text(json.dumps(dict(log=trace.path.name, sha256=sha(trace.path),
                        bounds_s=[lo,hi],finals=finals,pending_ms=pending),indent=2)+"\n",encoding="utf8")
        return
    out = []
    for i in range(19,31):
        sid = f"A{i:02d}"
        bounds = natural(review["marks"],sid)
        x = extract(src,bounds)
        offset = int(rng.integers(0,len(noise)-len(x)+1))
        for db in (None,0,5,10):
            y = x if db is None else mix(x,noise[offset:offset+len(x)],db)
            for rep in range(1,6):
                finals,pending = replay(engine, y)
                row = dict(sid=sid, nominal_db=db, rep=rep, bounds_s=bounds,
                           tail_ms=round((bounds[1]-next(r["voice"][1] for r in review["marks"]
                                                if r["sid"]==sid))*1000),
                           offset=offset, pending_ms=pending, finals=finals)
                trace("stream", **row)
                out.append(row)
        print(sid,"done",flush=True)
    export(out,trace.path)


def export(rows,path):
    assert len(rows) == len({(r["sid"],r["rep"],r["nominal_db"]) for r in rows}) == 240
    summary = []
    report = ["# 指挥员急停短句回放", "",
              "取同一原始录音中上一句结束后 300 ms 到下一句开始前 300 ms。每条按 100 ms 分块，末块保留原长，不补零。使用默认降噪和 800 ms 判停。各条件重复 5 次，共 12 条原句。回放没有接入真实麦克风、按键或 ROS。",
              "", "现行方案取 VAD 区间前后各最多 500 ms。候选方案只取 VAD 起点前连续 500 ms 的原始信号，不足则拒绝。两者共用同一次转写和 VAD，信噪比公式、3 dB 门限不变。命中要求最终句放行且正文含 M6 关键词。新增放行指原方案未放行的同一段，不能直接判为误放。", "",
              "|整段机器声 SNR|急停命中 现行 / 候选（25）|其他误触 现行 / 候选（35）|无最终句（60）|新增放行段|",
              "|---|---|---|---|---|"]
    for db in (None,0,5,10):
        part = [r for r in rows if r["nominal_db"]==db]
        count = lambda key,stop: sum(any(f[key] for f in r["finals"]) for r in part if (r["sid"] in STOP)==stop)
        add = sum(f["status"]!="ok" and f["rolling_status"]=="ok" for r in part for f in r["finals"])
        empty = sum(not r["finals"] for r in part)
        stats = [count("hit",True),count("rolling_hit",True),count("hit",False),count("rolling_hit",False)]
        summary.append(dict(nominal_db=db, current=stats[0], candidate=stats[1],
                            false_current=stats[2], false_candidate=stats[3], no_final=empty, new_accept=add))
        report.append(f"|{db if db is not None else '原声'}|{stats[0]} / {stats[1]}|{stats[2]} / {stats[3]}|{empty}|{add}|")
    report += ["","|原声样本|尾部 ms|现行放行次数|现行命中|候选命中|无最终句|","|---|---|---|---|---|---|"]
    for sid in sorted(STOP):
        p = [r for r in rows if r["sid"]==sid and r["nominal_db"] is None]
        n = lambda k: sum(any(f[k] for f in r["finals"]) for r in p)
        ok = sum(any(f["status"]=="ok" for f in r["finals"]) for r in p)
        report.append(f"|{sid}|{p[0]['tail_ms']}|{ok}|{n('hit')}|{n('rolling_hit')}|{sum(not r['finals'] for r in p)}|")
    for r in rows:
        for f in r["finals"]:
            del f["raw_text"]
    dest = HERE/"results"/"estop_stream"
    dest.with_suffix(".json").write_text(json.dumps(dict(log=path.name,sha256=sha(path),summary=summary,
                                                   trials=rows),ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    report += ["","无最终句与低信噪拒绝分列。短尾可能不足以触发判停。同一句反复回放无法代表不同说话人。", "",path.name]
    dest.with_suffix(".md").write_text("\n".join(report)+"\n", encoding="utf8")
    print(*report,sep="\n")


if __name__=="__main__":
    offline_entry(run,__file__)
