"""Decode local phone takes. Energy segmentation, then optional hash-bound independent review."""
import argparse
import csv
import json
from pathlib import Path
import sys
from datetime import datetime
import numpy as np
import soundfile as sf
from common import ASSETS, NOISES, Trace, lines, sha

SR = 16000
FRAME = 320


def decode(path):
    import av
    with av.open(str(path)) as f:
        stream = f.streams.audio[0]
        meta = dict(codec=stream.codec_context.name, rate=stream.rate,
                    channels=stream.channels, decoder=av.__version__)
        convert = av.AudioResampler(format="fltp", layout="mono", rate=SR)
        y = [o.to_ndarray().ravel() for frame in f.decode(audio=0) for o in convert.resample(frame)]
        y.extend(o.to_ndarray().ravel() for o in convert.resample(None))
    return np.concatenate(y), meta


def envelope(x):
    blocks = x[:len(x)//FRAME*FRAME].reshape(-1,FRAME)
    return 10*np.log10(np.mean(blocks**2,axis=1)+1e-12)


def runs(levels, floor):
    active = np.flatnonzero(levels > floor + 12)
    return [(int(g[0]),int(g[-1])+1) for g in np.split(active, np.flatnonzero(np.diff(active)>1)+1)
            if len(g)>=3]


def energy_end(levels, floor):
    spans = runs(levels,floor)
    return spans[-1][1]*20 if spans else None


def detect(levels, floor):
    groups = []
    for start, end in runs(levels,floor):
        if groups and start-groups[-1][1] < 90:
            groups[-1] = (groups[-1][0],end)
        else:
            groups.append((start,end))
    return groups


def write_csv(path, rows):
    with path.open("x",newline="",encoding="utf-8-sig") as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def unique(raw,i):
    items = list(raw.glob(f"take{i}*.m4a"))
    if len(items)!=1:
        raise SystemExit(f"Expected a single take{i} file. Found {items}")
    return items[0]


def extract(x, bounds):
    a,b = [round(t*SR) for t in bounds]
    if not 0<=a<b<=len(x):
        raise ValueError(bounds)
    return x[a:b]


def auto_marks(candidates, sources, floors, refs, work):
    """Stop on count mismatches. A repeated ID is reviewed before selecting the last take."""
    one,two = candidates[1],candidates[2]
    gaps = [i for i in range(1,len(one)) if one[i][0]-one[i-1][1]>=250]
    if len(gaps)!=1 or len(two)!=len(NOISES):
        raise SystemExit(f"Review required. Groups {gaps}, noise {len(two)}. See {work}")
    if gaps[0]!=30 or len(one)!=50:
        raise SystemExit(f"Expected 30 + 20, got {gaps[0]} + {len(one)-gaps[0]}. See {work}")
    marks=[]
    for sid,(a,b) in zip(refs,one):
        spans=runs(envelope(sources[1])[a:b],floors[1])
        gap=max(((u[1],v[0]) for u,v in zip(spans,spans[1:])),key=lambda p:p[1]-p[0],default=(0,0))
        marks.append(dict(sid=sid,source=1,window=[max(0,a-25)*.02,min((b+75)*.02,len(sources[1])/SR)],
                          voice=[a*.02,b*.02],pause=[(a+k)*.02 for k in gap],rejected=False))
    return marks,{k:[a*.02,b*.02] for k,(a,b) in zip(NOISES,two)}


def sheet(folder, group, data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,axes=plt.subplots(10,2 if group=="B" else 3,figsize=(14,14),layout="constrained")
    fig.suptitle(group+" 组 · 手机录音逐句核对     蓝色为波形，绿线为复核句尾，虚线为能量估计，橙色为句内停顿",fontsize=15)
    for ax,(sid,x,row) in zip(axes.flat,data):
        n=len(x)//80
        chunks=x[:n*80].reshape(n,80)
        ax.fill_between(np.arange(n)*.005,chunks.min(1),chunks.max(1),color="#16647f",lw=.4)
        ax.axvline(0,color="#182a4e")
        ax.axvline(len(x)/SR,color="#182a4e")
        ax.axvline(row["reviewed_end_ms"]/1000,color="#16814b",lw=1.5)
        if row["end_ms"] is not None:
            ax.axvline(row["end_ms"]/1000,color="#b44054",ls="--",lw=1)
        if group=="B":
            ax.axvspan(row["pause_start_ms"]/1000,row["pause_end_ms"]/1000,color="#ffb340",alpha=.5)
        ax.set_xlim(-.03,len(x)/SR+.03)
        ax.set_yticks([])
        ax.tick_params(axis="x",labelsize=8,pad=1)
        ax.spines[:].set_visible(False)
        ax.set_title(sid+"   "+row["flags"],loc="left",fontsize=9,pad=0)
    fig.savefig(folder/f"contact_sheet_{group}.png",dpi=118)
    plt.close(fig)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--review",type=Path,help="Hash-bound timestamp annotations, reviewed independently of ASR")
    ap.add_argument("--raw",type=Path,default=ASSETS/"m4_raw")
    ap.add_argument("--check-decoder",action="store_true")
    args=ap.parse_args()
    if args.check_decoder:
        import av
        print("PyAV", av.__version__)
        return
    refs={r["id"]:r["text"] for tag in "AB" for r in lines(tag+".csv")}
    audit=json.loads(args.review.read_text(encoding="utf8")) if args.review else None
    if audit and audit["mode"]!="reviewed_audio_and_energy_20ms":
        raise SystemExit("Unexpected label source")
    work=ASSETS/"m4_logs"/datetime.now().strftime("ingest-%Y%m%d-%H%M%S-%f")
    work.mkdir(parents=True)
    print("audit",work,flush=True)
    audio,floors,candidates={},{},{}
    srcrows=[]
    for i in ([1,2,3] if audit else [1,2]):
        path=unique(args.raw,i)
        digest=sha(path)
        if audit and digest!=audit["hashes"][str(i)]:
            raise SystemExit(f"Wrong recording for {path.name}; review invalid")
        x,meta=decode(path)
        audio[i]=x
        levels=envelope(x)
        floor=float(np.percentile(levels[:250],20))
        floors[i]=floor
        spans=detect(levels,floor)
        candidates[i]=spans
        srcrows.append(dict(source=path.name,sha256=digest,seconds=len(x)/SR,**meta,
                            first_5s_p20_dbfs=floor,auto_groups=len(spans)))
        print(i,len(spans),floor,flush=True)
    write_csv(work/"sources.csv",srcrows)
    write_csv(work/"automatic.csv",[dict(source=i,start_s=a*.02,end_s=b*.02)
                                    for i in candidates for a,b in candidates[i]])
    if audit:
        marks,noise=audit["marks"],audit["noise"]
    else:
        marks,noise=auto_marks(candidates,audio,floors,refs,work)
    selected=[r for r in marks if not r["rejected"]]
    if sorted(r["sid"] for r in selected)!=sorted(refs) or set(noise)!=set(NOISES):
        raise SystemExit("Count/ID mismatch; inspect "+str(work))
    root=ASSETS
    if any(any((root/k).glob("*")) for k in ("m4_recordings","m4_noise")):
        root=work/"new_import"
        print("Existing files kept. New root:",root,flush=True)
    rec,amb=root/"m4_recordings",root/"m4_noise"
    rejected=rec/"rejected"
    rejected.mkdir(exist_ok=True,parents=True)
    amb.mkdir(exist_ok=True,parents=True)
    for name,bounds in noise.items():
        x=extract(audio[2],bounds)
        if len(x)<15*SR:
            raise SystemExit(f"Short noise clip {name}")
        store_pcm(amb/(name+".wav"),x)
    figures={"A":[],"B":[]}
    rows=[]
    for mark in sorted(marks,key=lambda r:(r["sid"],not r["rejected"])):
        sid,i=mark["sid"],mark["source"]
        a,b=mark["window"]
        x=extract(audio[i],(a,b))
        last=energy_end(envelope(x),floors[i])
        voice=round((mark["voice"][1]-a)*1000)
        p,q=[round((v-a)*1000) for v in mark["pause"]] if mark["pause"] else (0,0)
        tail=round(len(x)/16)-voice
        if not (0<voice<=len(x)/16 and 0<=p<=q<=voice):
            raise ValueError(f"Invalid reference {sid}")
        flags=[]
        if sid.startswith("B"):
            if tail<1200: flags.append(f"短尾 {tail}ms")
            if not 300<=q-p<=1000: flags.append(f"停顿 {q-p}ms")
        if last is None or abs(last-voice)>100: flags.append("复核能量线")
        if mark["rejected"]: flags.append("保留重录前版本")
        name=("rejected/"+sid+"-first" if mark["rejected"] else sid)+".wav"
        store_pcm(rec/name,x)
        row=dict(id=sid,file=name,sha256=sha(rec/name),source=i,start_s=a,stop_s=b,
                 selected=not mark["rejected"],end_ms=last,method="energy_v1",
                 reviewed_end_ms=voice,reviewed_method="waveform_20ms" if audit else "energy_v1",
                 pause_start_ms=p,pause_end_ms=q,tail_ms=tail,flags="  ".join(flags))
        rows.append(row)
        if row["selected"]: figures[sid[0]].append((sid,x,row))
    for group,data in figures.items():
        sheet(rec,group,data)
    write_csv(rec/"ends.csv",[{k:r[k] for k in ("id","end_ms","method","reviewed_end_ms",
              "reviewed_method","pause_start_ms","pause_end_ms","tail_ms","flags")} for _,_,r in figures["B"]])
    write_csv(work/"windows.csv",rows)
    print(rec,"boundaries frozen before ASR",flush=True)
    # No VAD input enters the boundary decision or the script reference.
    from asr_engine import Engine
    from rapidfuzz.distance import Levenshtein
    from run_asr_bench import norm
    from audio_io import load_wav
    log=Trace(work,"cpu",dict(reviewed=bool(audit),review_sha=sha(args.review) if audit else None),"align")
    intervals=[]
    def observe(event,**kw):
        if event=="vad_end": intervals.append(kw["intervals"])
        log(event,**kw)
    engine=Engine("cpu",observe)
    with (rec/"review.csv").open("x",newline="",encoding="utf-8-sig") as f:
        for i,r in enumerate(rows):
            sid=r["id"]
            log("alignment",sid=sid,selected=r["selected"])
            result=engine.file(load_wav(rec/r["file"]))
            hyp="".join(result.segments)
            ref=refs[sid]
            cer=Levenshtein.distance(norm(hyp),norm(ref))/len(norm(ref))
            vad=intervals[-1]
            extra=dict(reference=ref,rough=hyp,cer=round(cer,4),status=result.status,
                       check="需人听" if cer else "一致",
                       vad_minus_energy_ms=vad[-1][1]-r["end_ms"] if vad and r["end_ms"] is not None else None)
            if i==0:
                writer=csv.DictWriter(f,fieldnames=[*r,*extra])
                writer.writeheader()
            writer.writerow(dict(**r,**extra))
            f.flush()
            print(sid,extra["check"],r["flags"],flush=True)
    print("Completed",rec,amb,work)


def store_pcm(path,x):
    with path.open("xb") as f:
        sf.write(f,x,SR,format="WAV",subtype="PCM_16")


def offline_entry(entry=main, script=__file__):
    """Use installed PyAV or the exact locally cached CPython 3.13 Windows wheel."""
    import importlib.util
    if importlib.util.find_spec("av") is not None:
        entry()
        return
    import os
    import subprocess
    import tempfile
    import zipfile
    if sys.platform!="win32" or sys.version_info[:2]!=(3,13):
        raise SystemExit("Provide a compatible local PyAV wheel for this interpreter.")
    caches=[base/"pip"/"cache"/"http-v2" for base in
            (Path(os.environ["LOCALAPPDATA"]), Path.home()/"AppData"/"Local")]
    expected="708a66c248848029bf518f0482b81c5803846f1b597ef8013b19c014470b620f"
    wheel=next((p for cache in caches for p in cache.rglob("*.body")
                if p.stat().st_size==32273242 and sha(p)==expected),None)
    if wheel is None:
        raise SystemExit("No verified local PyAV 16.0.1 wheel found. No network requests made.")
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(wheel) as z:
            z.extractall(tmp)
        env=dict(os.environ,PYTHONPATH=tmp)
        result=subprocess.run([sys.executable,"-B","-X","utf8",script,*sys.argv[1:]],env=env)
    raise SystemExit(result.returncode)


if __name__=="__main__":
    offline_entry()
