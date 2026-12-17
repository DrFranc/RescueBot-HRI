"""Supplement only. No annotations enter VAD. Use them afterwards to spot merged IDs."""
import json
from aggregate import write
from common import HERE, WORK, Trace, sha
from ingest_takes import extract, offline_entry
from run_estop_stream import load_take, REVIEW
from asr_engine import Engine, CommandStream


def run():
    review=json.loads(REVIEW.read_text(encoding="utf8"))
    engine=Engine()
    log=Trace(WORK,"cpu",dict(review=sha(REVIEW)), "Bcontinuous")
    print(log.path)
    out=[]
    for take in (1,3):
        marks=[r for r in review["marks"] if r["source"]==take and r["sid"].startswith("B")]
        x=load_take(review,take)
        start=marks[0]["window"][0]
        # End before V01 on the replacement take.
        x=extract(x,(start,len(x)/16000 if take==1 else 11.92))
        for ms in (300,800):
            stream=CommandStream(engine,ms)
            spans=[]
            onset=None
            def capture(event,**kw):
                nonlocal onset
                if event=="vad_end":
                    for a,b in kw["intervals"]:
                        if a>=0:
                            onset=a
                        if b>=0 and onset is not None:
                            spans.append((onset,b))
                            onset=None
            engine.log=capture
            count=0
            for i in range(0,len(x),1600):
                for rec,_,end in stream.push(x[i:i+1600]):
                    a,b=spans[count]
                    count+=1
                    assert b==end
                    ids=[r["sid"] for r in marks if r["voice"][0]<start+b/1000 and
                         r["voice"][1]>start+a/1000]
                    item=dict(take=take,setting=ms,segment=count,onset_ms=a,end_ms=b,
                              overlaps=" ".join(ids),status=rec.status)
                    out.append(item)
                    log("continuous",**item,raw_text="".join(rec.segments))
            log("end",take=take,setting=ms,pending_ms=onset)
            print(take,ms,count,"pending",onset)
    write(HERE/"results","B_continuous.csv",out)


if __name__=="__main__":
    offline_entry(run,__file__)
