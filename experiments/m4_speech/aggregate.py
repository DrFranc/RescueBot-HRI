"""Export only non-speech statistics. Verify the underlying recordings and retain every trial."""
from pathlib import Path
import csv
import json
from statistics import mean, median
from common import NOISES, REC, read_rows, describe, sha


def write(out,filename,rows):
    with (out/filename).open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def latencies(seq):
    stats=describe(seq)
    return dict(n=stats["n"],p50_ms=stats.get("p50"),max_ms=stats.get("maximum"),p95_ms=stats.get("p95"))


def export(root, opts, a,b,c,d):
    # plot_m4.complete has already checked the condition grid.
    meta={}
    for key,events in zip("abcd",(a,b,c,d)):
        path=Path(getattr(opts,key))
        if len({r["run_id"] for r in events})!=1:
            raise ValueError(f"Mixed log: {key}")
        meta[key]=dict(log=path.name,commit=events[0]["commit"],count=len(events),sha256=sha(path))
    (root/"runs.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")

    manifest=next(p for p in opts.a.parent.glob("manifest-*.jsonl")
                  if sha(p)==a[0]["params"]["manifest_sha"])
    mixes=read_rows(manifest,"mixture")
    files={(r["sid"],r["noise"],r["nominal_db"]):r for r in mixes}
    if len(files)!=len(mixes) or len(a)!=len(files)*2:
        raise ValueError("Manifest and ASR grid differ")
    for r in a:
        source=files[r["sid"],r["noise"],r["nominal_db"]]
        if r["audio_hash"]!=source["sha256"] or sha(Path(source["path"]))!=r["audio_hash"]:
            raise ValueError("Mixture changed")
    for r in b:
        if r["audio_hash"]!=sha(REC/(r["sid"]+".wav")):
            raise ValueError("Endpoint material changed")
    out=[]
    for noise in NOISES:
        for snr in (None,10,5,0):
            for denoise in (False,True):
                rows=[r for r in a if (r["noise"],r["nominal_db"],r["denoise"])==(noise,snr,denoise)]
                out.append(dict(background=noise,snr_db="clean" if snr is None else snr,
                    denoise=denoise,n=len(rows),mean_cer=mean(r["cer"] for r in rows),
                    matches_clean=mean(r["matches_clean"] for r in rows) if snr is not None else "",
                    m5_rejections=sum(r["rejected"] for r in rows),
                    asr_not_ok=sum(r["status"]!="ok" for r in rows)))
    write(root,"A_summary.csv",out)
    out=[]
    for r in read_rows(opts.a,"bootstrap"):
        for i in (2,5):
            out.append(dict(background=r["noise"],snr_db=r["nominal_db"],metric=r["columns"][i],
                            n=r["n"],on_minus_off=r["means"][i],lower95=r["ci95"][0][i],upper95=r["ci95"][1][i]))
    write(root,"A_paired.csv",out)
    out=[]
    for ms in (300,800):
        group=[r for r in b if r["vad_end_ms"]==ms]
        for name,rows in (("all",group),("complete_tail",[r for r in group if not r["short_tail"]]),
                          ("short_tail",[r for r in group if r["short_tail"]]),
                          ("pause_300_1000",[r for r in group if 300<=r["pause_ms"]<=1000])):
            if not rows:
                continue
            z=[r["latency_ms"] for r in rows if not r["missed"]]
            out.append(dict(setting_ms=ms,subset=name,trials=len(rows),split=sum(r["split"] for r in rows),
                        split_rate=mean(r["split"] for r in rows),in_pause=sum(r["pause_split"] for r in rows),
                        missing=sum(r["missed"] for r in rows),early=sum(t<0 for t in z),**latencies(z)))
    write(root,"B_summary.csv",out)
    export_c(root,opts.c,c)
    out=[]
    for k in ("cancel_only","interrupt_current","estop"):
        group=[r for r in d if r["kind"]==k]
        vals=[r["latency_ms"] for r in group if r["interrupted"]]
        out.append(dict(kind=k,trials=len(group),failed=len(group)-len(vals),
                        at_least_300=sum(t>=300 for t in vals),**latencies(vals)))
    write(root,"D_summary.csv",out)


def export_c(root,path,c,suffix=''):
    out=[dict(mode=mode,cold=cold,**latencies([r["latency_ms"] for r in c
          if r["mode"]==mode and r["cold"]==cold])) for mode in ("whole","split") for cold in (True,False)]
    write(root,f"C_summary{suffix}.csv",out)
    # Keep stream creation separate, regardless of the test order.
    trials={r["received_ns"]:r for r in c if not r["cold"]}
    parts={"whole":[],"split":[]}
    current=None
    for line in path.read_text(encoding="utf-8").splitlines():
        event=json.loads(line)
        if event["event"]=="tts_received":
            current=trials[event["received_ns"]]
            opened,first=None,None
        elif current is not None and event["event"]=="stream_open":
            opened=event["open_ms"]
        elif current is not None and event["event"]=="synthesis" and first is None:
            first=event["synth_ms"]
        elif current is not None and event["event"]=="first_write":
            parts[current["mode"]].append((opened,first,current["latency_ms"]-opened))
            current=None
    if any(len(rows)!=60 for rows in parts.values()):
        raise ValueError("Missing C warm trial timing events")
    write(root,f"C_components{suffix}.csv",[
        dict(mode=k,n=len(rows),open_p50_ms=median(r[0] for r in rows),
             first_synth_p50_ms=median(r[1] for r in rows),
             latency_minus_open_p50_ms=median(r[2] for r in rows)) for k,rows in parts.items()])
