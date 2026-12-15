"""B-v2. Count all segments including rejected ones, but never act on a rejected text."""
from pathlib import Path
import sys
from common import HERE, WORK, lines, read_rows, sha
from aggregate import write, latencies
from brain import Brain
from run_asr_bench import LocalRules
from m4_core import Recognition
from plot_m4 import complete

DEST = HERE/"results"


def action(packet):
    return packet["action"]+("/"+packet["params"]["zone_id"] if "zone_id" in packet["params"] else "")


def analyze(row, expected, brain):
    actions = []
    for seg in row["finals"]:
        result = Recognition([seg["raw"]],seg["confidence"],None,seg["status"])
        reply = brain.handle_asr(result.payload("review-"+row["sid"]))
        actions.append(action(reply))
    valid = [a for a in actions if a!="reject"]
    return dict(sid=row["sid"], setting_ms=row["vad_end_ms"], pause_ms=row["pause_ms"],
                tail_ms=row["tail_ms"], pending=row["pending"], outcome=row["outcome"],
                finals=len(actions), split_at_pause=row["pause_split"], expected=expected,
                segments=" | ".join(actions), different_after_split=bool(row["pause_split"] and valid and valid!=[expected]),
                conflicting=len(set(valid))>1, latency_ms=row["latency_ms"])


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family":"Microsoft YaHei","axes.unicode_minus":False})
    fig,ax = plt.subplots(figsize=(10,4.6),layout="constrained")
    for ms,color,marker,dy in [(300,"#106b77","o",.09),(800,"#ba5120","^",-.09)]:
        for r in rows:
            if r["setting_ms"]!=ms:
                continue
            x,y=r["pause_ms"],int(r["split_at_pause"])+dy
            ax.scatter(x,y,s=64,marker=marker,edgecolor=color,linewidth=1.5,
                       facecolor="none" if r["outcome"]=="censored" else color)
            if r["split_at_pause"] and ms==300:
                ax.annotate(r["sid"],(x,y),xytext=(-7,11),textcoords="offset points",fontsize=9)
        ax.scatter([],[],s=64,c=color,marker=marker,label=f"{ms} ms 判停")
        ax.axvline(ms,color=color,ls="--",lw=1.2,alpha=.7)
    ax.set(ylim=(-.34,1.45),xlim=(0,1520),yticks=[0,1],yticklabels=["未观察到","停顿内切分"],xlabel="标注的句内停顿时长（ms）")
    ax.set_title("同一批 20 句指令在两档判停设置下的切分位置",loc="left",pad=12,fontsize=15)
    ax.spines[["top","right"]].set_visible(False)
    ax.legend(loc="center right",frameon=False)
    fig.supxlabel("空心表示尾段观察不完整。相同停顿时长的点可能重合，纵向错开用于区分两档。",fontsize=9,color="#42576b")
    fig.savefig(DEST/"03_pause_v2.png",dpi=160)
    plt.close(fig)


def run(path):
    data = read_rows(path,"B")
    refs = {r["id"]:r["text"] for r in lines("B.csv")}
    complete(data,["sid","vad_end_ms"],{(i,m) for i in refs for m in (300,800)},"B-v2")
    base = WORK/data[0]["params"]["folder"]
    if sha(base/"ends.csv")!=data[0]["params"]["ends_hash"]:
        raise ValueError("B-v2 source changed")
    brain = Brain(cloud=LocalRules())
    assert brain.min_asr_confidence==.5
    rows=[]
    for r in data:
        assert r["audio_hash"]==sha(base/(r["sid"]+".wav"))
        expected = action(brain.command(refs[r["sid"]]))
        rows.append(analyze(r,expected,brain))
    stats=[]
    for ms in (300,800):
        sample = [r for r in rows if r["setting_ms"]==ms]
        complete_rows = [r for r in sample if r["outcome"]=="complete"]
        full = [r for r in sample if r["tail_ms"] >= ms+1000]
        stats.append(dict(ms=ms,n=len(sample),multi=sum(r["finals"]>1 for r in sample),
                          pause_cut=sum(r["split_at_pause"] for r in sample),
                          no_final=sum(r["finals"]==0 for r in sample),
                          censored=sum(r["outcome"]=="censored" for r in sample),
                          missed=sum(r["outcome"]=="missed" for r in sample),
                          sufficient_tail=len(full),
                          changed=sum(r["different_after_split"] for r in sample),
                          conflicts=sum(r["conflicting"] for r in sample),
                          latency_n=len(complete_rows),
                          p50_ms=latencies([r["latency_ms"] for r in complete_rows])["p50_ms"]))
    write(DEST,"B_actions_v2.csv",rows)
    write(DEST,"B_summary_v2.csv",stats)
    plot(rows)
    print(path.name,sha(path))
    for r in stats:
        print(r)
    for r in rows:
        if r["split_at_pause"] or r["conflicting"]:
            print(r["sid"],r["setting_ms"],r["expected"],r["segments"],r["outcome"])


if __name__=="__main__":
    run(Path(sys.argv[1]))
