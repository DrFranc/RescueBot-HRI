"""Replay the original B streams, matching every original record before exporting metrics."""
import json
from pathlib import Path

import numpy as np

from common import HERE, WORK, lines, read_rows, sha
from aggregate import write
from ingest_takes import extract, offline_entry
from run_estop_stream import REVIEW, load_take
from asr_engine import CommandStream, Engine, estimate_snr
from brain import Brain
from run_asr_bench import LocalRules
from report_vad_v2 import action

ORIGINAL = WORK / "Bcontinuous-20261216-001003-5ac02f4b.jsonl"


class Observe:
    """Inspect the actual view passed to ASR, without reconstructing its padding rule."""
    def __init__(self, engine):
        self.detect = engine.detect
        self.recognize = engine.transcribe
        self.spans = []

    def transcribe(self, raw, filtered, intervals):
        stream = self.stream
        assert len(intervals) == 1 and np.shares_memory(raw, stream.raw)
        base = stream.offset + (raw.ctypes.data-stream.raw.ctypes.data)//raw.itemsize
        lo, hi = intervals[0]
        assert np.array_equal(self.source[base:base+len(raw)], raw)
        outside = np.concatenate([raw[:lo], raw[hi:]])
        rec = self.recognize(raw, filtered, intervals)
        assert estimate_snr(raw, intervals) == rec.snr_db
        def power(seq):
            return float(np.mean(seq.astype("float64")**2)) if len(seq) else None
        self.spans.append(dict(
            onset_ms=(base+lo)//16, end_ms=(base+hi)//16,
            raw_start_ms=base/16, raw_end_ms=(base+len(raw))/16,
            available_ms=(stream.offset+len(stream.raw))/16, outside_samples=len(outside),
            speech_power=power(raw[lo:hi]), noise_power=power(outside), snr_db=rec.snr_db))
        return rec


def run():
    review = json.loads(REVIEW.read_text(encoding="utf8"))
    records = read_rows(ORIGINAL, "continuous")
    assert len(records) == 44 and all(r["params"]["review"]==sha(REVIEW) for r in records)
    brain = Brain(cloud=LocalRules())
    assert brain.min_asr_confidence == .5
    refs = {r["id"]:r["text"] for r in lines("B.csv")}
    expected = {k:action(brain.command(v)) for k,v in refs.items()}
    engine = Engine()
    out = []
    print("input", ORIGINAL.name, sha(ORIGINAL), "review", sha(REVIEW), flush=True)
    for take in (1,3):
        marks = [r for r in review["marks"] if r["source"]==take and r["sid"].startswith("B")]
        x = load_take(review,take)
        start = marks[0]["window"][0]
        x = extract(x, (start, len(x)/16000 if take==1 else 11.92))
        print("take", take, "start_s",start,"samples",len(x),"sha256",review["hashes"][str(take)])
        for ms in (300,800):
            reader = Observe(engine)
            reader.source = x
            stream = reader.stream = CommandStream(reader,ms)
            for i in range(0,len(x),1600):
                for rec,_,end in stream.push(x[i:i+1600]):
                    span = reader.spans.pop(0)
                    a,b = span.pop("onset_ms"),span.pop("end_ms")
                    ids = [r["sid"] for r in marks if r["voice"][0]<start+b/1000
                           and r["voice"][1]>start+a/1000]
                    old = records[len(out)]
                    item = dict(take=take, setting=ms, segment=old["segment"], onset_ms=a,
                                end_ms=b, overlaps=" ".join(ids), status=rec.status)
                    if end!=b or any(old[k]!=v for k,v in item.items()) or old["raw_text"]!="".join(rec.segments):
                        raise ValueError(f"Original event {len(out)+1} did not reproduce. No export.")
                    packet = brain.handle_asr(rec.payload(f"B-{ms}-{take}-{len(out)}"))
                    row = dict(**item, **span, action=action(packet),
                               reference=" + ".join(expected[k] for k in ids),
                               missed_initial_go=(not old["raw_text"].strip().startswith("去"))
                               if len(ids)==1 and ids[0]=="B18" and refs["B18"].startswith("去") else "")
                    out.append(row)
                    if ids==["B04"]:
                        print(row)
            assert not reader.spans and stream.start is None
    assert len(out) == len(records)
    print("Matched segments/status/timing/recognition against original:",len(records))
    write(HERE/"results","B_continuous_actions.csv",out)


if __name__=="__main__":
    offline_entry(run,__file__)
