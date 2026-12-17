"""Hold/release replay through audio_io.microphone with deterministic input callbacks."""
import asyncio
from itertools import product
import json
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from common import HERE, WORK, Trace, sha
import audio_io
from asr_engine import CommandStream, Engine
from ingest_takes import extract, offline_entry
from run_estop_stream import REVIEW, STOP, hit, load_take

BEFORE = (0, 100, 200, 500)
AFTER = (0, 200, 500)
REPEATS = range(1, 6)


def key_window(src, voice, before, after):
    return extract(src, (voice[0]-before/1000, voice[1]+after/1000))


class Done(Exception):
    pass


class Input:
    """Drive a single production callback per consumer read. No OS input or queue overflow."""
    def __init__(self, samples):
        self.samples = samples
        self.i = 0
        self.pressed = False
        self.item = None

    def open(self, **options):
        self.callback = options["callback"]
        assert options["blocksize"] == 1600 and options["samplerate"] == 16000
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def put_nowait(self, data):
        self.item = data

    def get(self, *args):
        if self.i > len(self.samples):
            raise Done()
        self.pressed = self.i < len(self.samples)
        if self.pressed:
            data = self.samples[self.i:self.i+1600,None]
            self.i += len(data)
        else:
            # Simulated F8 release. The callback drops this block before VAD.
            data = np.zeros((1600,1),dtype="f")
            self.i += 1
        self.callback(data, len(data), None, False)
        return self.item


async def replay(stream, samples):
    device = Input(samples)
    output = SimpleNamespace(playing=False, blocked_session=lambda: None)
    keyboard = SimpleNamespace(GetAsyncKeyState=lambda key: 0x8000 if device.pressed else 0)
    queue = SimpleNamespace(Queue=lambda **kw:device, Full=audio_io.queue.Full, Empty=audio_io.queue.Empty)
    results = []
    async def receive(rec, barge):
        payload = rec.payload("window", barge=barge)
        results.append(dict(snr_db=rec.snr_db, status=payload["audio_status"],
                            hit=hit(payload["audio_status"],payload["text"])))
    with patch.object(audio_io,"queue",queue), patch.object(audio_io,"sd",SimpleNamespace(InputStream=device.open)), \
            patch.object(audio_io,"ctypes",SimpleNamespace(windll=SimpleNamespace(user32=keyboard))):
        try:
            await audio_io.microphone(stream,output,"ptt",receive,None,lambda *a,**k:None)
        except Done:
            return results
    raise RuntimeError("Unexpected end of microphone loop")


def export_rows(rows, log):
    expected = set(product(STOP,BEFORE,AFTER,REPEATS))
    keys = {(r["id"],r["before_ms"],r["after_ms"],r["repeat"]) for r in rows}
    if keys != expected or len(rows)!=len(keys):
        raise ValueError("Expected 5 phrases x 12 windows x 5 repeats")
    table=[]
    report=["# F8 按键窗口与急停命中", "",
            "本人录制的 5 条原声，每条每格重复 5 次。100 ms 一块，最后不足一块按真实长度输入。按键和声卡用替身，F8 松键走现有 microphone 逻辑，补零只用于 800 ms 判停，SNR 只看有效采样。使用本地模型和默认降噪。",
            "", "命中要求 M4 放行且最终正文含 M6 急停词。每格 25 次回放，列内每个数字是对应原声的命中次数。没有测真实按键、声学回声、桥接或 M6 响应。", "",
            "|前置 ms|尾部 ms|A22|A24|A25|A26|A27|总命中|无最终句|有拒绝|",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for pre,post in product(BEFORE,AFTER):
        cell=[r for r in rows if (r["before_ms"],r["after_ms"])==(pre,post)]
        counts=[sum(r["hit"] for r in cell if r["id"]==sid) for sid in sorted(STOP)]
        missing=sum(not r["finals"] for r in cell)
        rejected=sum(any(f["status"]=="low_snr_rejected" for f in r["finals"]) for r in cell)
        table.append(dict(before_ms=pre,after_ms=post,by_id=dict(zip(sorted(STOP),counts)),
                          hits=sum(counts),no_final=missing,rejected=rejected))
        report.append("|"+"|".join(map(str,[pre,post,*counts,sum(counts),missing,rejected]))+"|")
    dest=HERE/"results"/"ptt_window"
    data=dict(log=log.name,sha256=sha(log),samples=5,trials=rows,summary=table)
    dest.with_suffix(".json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    report.extend(["","同一条录音重复回放，不能按 25 位独立说话人计算。前后环境声由单人波形标注决定。", "",log.name])
    dest.with_suffix(".md").write_text("\n".join(report)+"\n",encoding="utf8")
    print(*report,sep="\n")


async def measure():
    review=json.loads(REVIEW.read_text(encoding="utf8"))
    src=load_take(review,1)
    voice={r["sid"]:r["voice"] for r in review["marks"] if r["source"]==1 and r["sid"] in STOP}
    trace=Trace(WORK,"cpu",dict(review_sha=sha(REVIEW),take_sha=review["hashes"]["1"],
                simulated_key=True,mic=False,end_ms=800,denoise=True),"PTT")
    print(trace.path,flush=True)
    engine=Engine()
    rows=[]
    for sid in sorted(STOP):
        for pre,post,rep in product(BEFORE,AFTER,REPEATS):
            x=key_window(src,voice[sid],pre,post)
            finals=await replay(CommandStream(engine,800),x)
            row=dict(id=sid,before_ms=pre,after_ms=post,repeat=rep,samples=len(x),
                     hit=any(f["hit"] for f in finals),finals=finals)
            trace("ptt_window",**row)
            rows.append(row)
        print(sid,len(rows),flush=True)
    export_rows(rows,trace.path)


if __name__=="__main__":
    offline_entry(lambda:asyncio.run(measure()),__file__)
