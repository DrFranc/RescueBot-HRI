"""Freeze B-v2 before VAD. Use the next physical utterance, not the next script ID."""
import csv
from datetime import datetime
import json
import subprocess
import sys
import numpy as np
from common import HERE, REC, WORK, lines, sha
from ingest_takes import energy_end, envelope, extract, store_pcm, sheet, write_csv, offline_entry
from run_estop_stream import REVIEW, load_take


def run():
    review = json.loads(REVIEW.read_text(encoding="utf8"))
    source = {i:load_take(review,i) for i in (1,3)}
    rows = [r for r in review["marks"] if r["sid"].startswith("B") and not r["rejected"]]
    # B09 is the only B utterance from take3. Its next utterance is V01.
    with (REC/"waveform_review"/"ends.csv").open(encoding="utf-8-sig") as f:
        old = list(csv.DictReader(f))
    expected = [r["id"] for r in lines("B.csv")]
    if (len(expected)!=20 or [r["id"] for r in old]!=expected or
            [r["sid"] for r in rows if r["source"]==1] != [i for i in expected if i!="B09"] or
            [r["sid"] for r in rows if r["source"]==3]!=["B09"] or len(rows)!=20):
        raise SystemExit("STOP: B IDs or original order changed")
    rows.sort(key=lambda r:r["sid"])
    out = WORK / datetime.now().strftime("B-v2-%Y%m%d-%H%M%S-%f")
    out.mkdir()
    print(out,flush=True)
    data = []
    for r,earlier in zip(rows,old,strict=True):
        i,sid = r["source"],r["sid"]
        x = source[i]
        a = r["window"][0]
        end = r["voice"][1]
        # take3 V01 first sustained onset at 12.22s (11.62 + 30 x 20 ms).
        next_times = [n["voice"][0] for n in rows if n["source"]==i and n["voice"][0]>end]
        if i==3:
            next_times.append(12.22)
        b = min(end+3.,len(x)/16000,min(next_times,default=float("inf"))-.3)
        clip = extract(x,(a,b))
        store_pcm(out/(sid+".wav"),clip)
        voice = int(earlier["reviewed_end_ms"])
        if voice!=round((end-a)*1000) or voice>len(clip)/16:
            raise ValueError(sid)
        floor = float(np.percentile(envelope(x[:80000]),20))
        tail = round(len(clip)/16)-voice
        for field in ("pause_start_ms","pause_end_ms","reviewed_end_ms"):
            earlier[field] = int(earlier[field])
        marks=dict(earlier,version="B-v2", reason="same take, next onset minus 300 ms or end + 3000 ms",
                   source=i, start_s=a, stop_s=b, tail_ms=tail, next_onset_s=min(next_times,default=None),
                   end_ms=energy_end(envelope(clip),floor), flags=f"尾部 {tail} ms",
                   reviewed_method="Codex energy 20ms, single annotation",sha256=sha(out/(sid+".wav")))
        data.append((sid,clip,marks))
    write_csv(out/"ends.csv",[r for _,_,r in data])
    sheet(out,"B",data)
    subprocess.run([sys.executable,"-B","-X","utf8",str(HERE/"run_vad_bench.py"),
                    "--v2","--ends",str(out/"ends.csv")],check=True)


if __name__=="__main__":
    offline_entry(run,__file__)
