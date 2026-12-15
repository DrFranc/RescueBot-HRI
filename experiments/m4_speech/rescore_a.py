"""Rescore the locked A log. No ASR, waveform synthesis or model invocation."""
import json
from statistics import mean, median
from pathlib import Path
import numpy as np
from rapidfuzz.distance import Levenshtein
from common import HERE, REC, WORK, NOISE, NOISES, lines, read_rows, sha
from run_asr_bench import LocalRules, norm
from run_estop_stream import STOP, REVIEW, hit
from brain import Brain
from aggregate import write
from audio_io import load_wav
from plot_m4 import complete

DEST = HERE/"results"
LEVELS = (10,5,0)


def counted(row, expected, raw):
    if row["status"]!="ok":
        return False
    if row["sid"] in STOP:
        return hit(row["status"],raw)
    return not row["rejected"] and row["intent"]==expected


def power(x):
    return float(np.mean(x.astype(float)**2))


def voice_db(x,n,span,nominal):
    # Same gain normalization for both sources cancels out of the ratio.
    return nominal+10*np.log10((power(x[span])/power(x))/(power(n[span])/power(n)))


def stats(rows):
    chars=sum(len(r["reference"]) for r in rows)
    edits=sum(Levenshtein.distance(r["reference"],r["transcript"]) for r in rows)
    return dict(n=len(rows),chars=chars,edits=edits,sentence_cer=mean(r["cer"] for r in rows),
                pooled_cer=edits/chars,old_matches_clean=mean(r["matches_clean"] for r in rows),
                m4_ok_and_action_correct=sum(r["correct"] for r in rows),
                action_correct_rate=mean(r["correct"] for r in rows),
                m4_not_ok=sum(r["status"]!="ok" for r in rows))


def load():
    desc=json.loads((DEST/"runs.json").read_text(encoding="utf8"))["a"]
    path=WORK/desc["log"]
    if sha(path)!=desc["sha256"]:
        raise ValueError("Wrong A log")
    rows=[]
    for line in path.read_text(encoding="utf8").splitlines():
        r=json.loads(line)
        if r["event"]=="vad_end":
            vad=r["intervals"]
        elif r["event"]=="asr_done":
            raw=r["raw_text"]
        elif r["event"]=="A":
            if not r["clean_reuse"]:
                assert norm(raw)==r["transcript"]
                r.update(vad=vad,raw=raw)
            rows.append(r)
    complete(rows,["sid","noise","nominal_db","denoise"],
             {(f"A{i:02d}",n,db,d) for i in range(1,31) for n in NOISES
              for db in (None,*LEVELS) for d in (True,False)},"A")
    manifest=next(p for p in WORK.glob("manifest-*.jsonl") if sha(p)==rows[0]["params"]["manifest_sha"])
    files = {(r["sid"],r["noise"],r["nominal_db"]):r for r in read_rows(manifest,"mixture")}
    marks = {r["sid"]:r for r in json.loads(REVIEW.read_text(encoding="utf8"))["marks"] if not r["rejected"]}
    brain = Brain(cloud=LocalRules())
    expected = {}
    for t in lines("A.csv"):
        cmd=brain.command(t["text"])
        assert cmd["validated"] or t["id"] in STOP
        expected[t["id"]]=[cmd["action"],cmd["params"]]
    snr, extremes, unique = [],[],[]
    for r in rows:
        sid,kind,db=r["sid"],r["noise"],r["nominal_db"]
        src=files[sid,kind,db]
        assert src["sha256"]==r["audio_hash"]==sha(Path(src["path"]))
        assert norm(src["reference"])==r["reference"]
        if db is None and kind!=NOISES[0]:
            continue
        r["correct"]=counted(r,expected[sid],r["raw"])
        unique.append(r)
        if db is None:
            continue
        if not r["denoise"]:
            clean=REC/(sid+".wav")
            noise=NOISE/(kind+".wav")
            assert sha(clean)==src["speech_hash"] and sha(noise)==src["noise_hash"]
            x=load_wav(clean)
            k=src["start_sample"]
            n=load_wav(noise)[k:k+len(x)]
            mark=marks[sid]
            left,right=[round((u-mark["window"][0])*16000) for u in mark["voice"]]
            value=voice_db(x,n,slice(left,right),db)
            snr.append(dict(sid=sid,noise=kind,nominal_db=db,voice_ms=(right-left)/16,voice_db=value))
        if r["estimated_db"] is not None and r["estimated_db"] < -80:
            y=load_wav(Path(src["path"]))
            mask=np.zeros(len(y),bool)
            for a,b in r["vad"]:
                mask[int(a*16):int(b*16)]=True
            p,n=power(y[mask]),power(y[~mask])
            assert p<=n and round(10*np.log10(1e-12/n),3)==r["estimated_db"]
            extremes.append(dict(sid=sid,noise=kind,nominal_db=db,denoise=r["denoise"],
                                 p=p,n=n,estimated_db=r["estimated_db"]))
    assert len(unique)==420 and len(snr)==180
    write(DEST,"A_voice_samples.csv",snr)
    write(DEST,"A_floor.csv",extremes)
    return unique,snr


def export(data,snr):
    summary,syntax,distributions = [],[],[]
    for kind,db in [("clean",None)]+[(n,b) for n in NOISES for b in LEVELS]:
        for d in (False,True):
            rows=[r for r in data if r["denoise"]==d and r["nominal_db"]==db and (db is None or r["noise"]==kind)]
            info=dict(noise=kind,nominal_db=db,denoise=d)
            metrics=stats(rows)
            assert metrics["chars"]==136 and metrics["n"]==30
            summary.append(dict(**info,**metrics))
            syntax.append(dict(**info,**{label:sum(r["cer"]==0 for r in rows if lo<=int(r["sid"][1:])<=hi)
                         for label,lo,hi in (("short_exact_of9",1,9),("polite_exact_of9",10,18))}))
    for db in LEVELS:
        a=[r for r in data if r["nominal_db"]==db]
        for kind in ("both",*NOISES):
            part=[r for r in snr if r["nominal_db"]==db and kind in ("both",r["noise"])]
            z=[r["estimated_db"] for r in a if kind in ("both",r["noise"]) and r["estimated_db"] is not None]
            for tag,sub in [("all",part),("up_to_1s",[r for r in part if r["voice_ms"]<=1000]),
                            ("over_1s",[r for r in part if r["voice_ms"]>1000])]:
                v=[r["voice_db"] for r in sub]
                distributions.append(dict(noise=kind, nominal_db=db, duration=tag, n=len(v),
                                    voice_min=min(v),voice_median=median(v),voice_max=max(v),
                                    estimate_n=len(z) if tag=="all" else "",
                                    estimate_median=median(z) if tag=="all" else ""))
    write(DEST,"A_metrics_v2.csv",summary)
    write(DEST,"A_phrasing.csv",syntax)
    write(DEST,"A_snr_v2.csv",distributions)
    for r in summary:
        print(r["noise"],r["nominal_db"],r["denoise"],r["edits"],r["m4_ok_and_action_correct"])
    return summary


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False,"font.size":10})
    for file,title,series in [
        ("01_CER_v2","按句与按字统计的识别错误率",
         [("sentence_cer","逐句等权"),("pooled_cer","总编辑次数 / 136 字")]),
        ("02_pairs_v2","原声一致率与指令正确率",
         [("old_matches_clean","与原声动作一致"),("m4_ok_and_action_correct","放行且动作正确")])]:
        fig,axes=plt.subplots(2,2,figsize=(10.2,6.5),layout="constrained",sharey=True)
        for j,(key,label) in enumerate(series):
            for k,(n,bg) in enumerate(zip(NOISES,("机器声","模拟风噪"))):
                ax=axes[j,k]
                for d,color,marker,name in [(False,"#1a617f","o","关闭降噪"),(True,"#bc4e21","s","开启降噪")]:
                    vals=[r[key]*(100/30 if key=="m4_ok_and_action_correct" else 100)
                          for r in rows if r["denoise"]==d and r["noise"] in ("clean",n)]
                    ax.plot(range(4),vals,marker=marker,lw=1.9,color=color,label=name)
                ax.set(xticks=range(4),xticklabels=["原声","10 dB","5 dB","0 dB"],ylim=(0,18 if file.startswith("01") else 105))
                ax.set_title(f"{bg}  ·  {label}",loc="left",fontsize=11)
                ax.set_ylabel("%")
                ax.grid(axis="y",alpha=.18)
                ax.spines[["top","right"]].set_visible(False)
        axes[0,0].legend(loc="upper left" if file.startswith("01") else "lower left",frameon=False,fontsize=9)
        fig.suptitle(title,fontsize=16)
        note="拒识前的转写也参与字错率统计" if file.startswith("01") else "一致率把两次都拒绝计为相同。正确率按 M5 本地规则及 M6 急停词核对"
        fig.supxlabel("每格 30 条，同一说话人，原声复用。"+note+"。",fontsize=9,color="#364d65")
        fig.savefig(DEST/(file+".png"),dpi=155)
        plt.close(fig)


if __name__=="__main__":
    plot(export(*load()))
