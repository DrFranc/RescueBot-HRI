"""Render only fully enumerated real runs. No fixture or placeholder charts."""
import argparse
from collections import Counter
from pathlib import Path
import numpy as np
from common import WORK, NOISES, require_assets, read_rows


def complete(rows, keys, expected, label):
    if len(rows) != len(expected) or {tuple(r[k] for k in keys) for r in rows} != expected:
        raise ValueError(f"{label}: incomplete or duplicate conditions. No figures written.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("a","b","c","d"):
        p.add_argument("--"+arg, type=Path, required=True)
    p.add_argument("--echo",type=Path,help="Optional separate, completed echo trial log")
    opts = p.parse_args()
    require_assets()
    a,b,c,d = (read_rows(getattr(opts, i), i.upper()) for i in "abcd")
    echo = read_rows(opts.echo or opts.d, "echo")
    dbs = [None,10,5,0]
    modes = ["whole","split"]
    noise_types = ["estop","question","noise60"]
    kinds = ["cancel_only", "interrupt_current", "estop"]
    complete(a, ["sid","noise","nominal_db","denoise"],
             {(f"A{i:02d}",n,db,q) for i in range(1,31) for n in NOISES for db in dbs for q in (False,True)}, "A")
    complete(b, ["sid","vad_end_ms"], {(f"B{i:02d}",ms) for i in range(1,21) for ms in (300,800)}, "B")
    complete(c, ["sid","mode","cold","repeat"],
             {(f"C{i:02d}",m,False,r) for i in range(1,16) for m in modes for r in range(1,5)}
             | {(f"C{i:02d}",m,True,1) for i in range(1,6) for m in modes}, "C")
    complete(d, ["kind","trial"], {(k,i) for k in kinds for i in range(1,21)}, "D")
    if echo or opts.echo:
        complete(echo, ["mode","condition"], {(m,n) for m in ("half","full") for n in noise_types}, "echo")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.spines.top":False,
                         "axes.spines.right":False, "axes.unicode_minus":False,
                         "axes.grid":True, "grid.alpha":.2, "font.size":11})
    root = WORK / ("plots-"+a[0]["run_id"])
    root.mkdir(exist_ok=True)
    from aggregate import export
    export(root,opts,a,b,c,d)
    ink="#153453"
    blue="#2164aa"
    green="#008473"
    amber="#b95320"
    plt.rcParams.update({"axes.edgecolor":"#c8d3df","text.color":ink,"axes.labelcolor":ink,
        "xtick.color":ink,"ytick.color":ink,"grid.color":"#8094aa","grid.alpha":.24,
        "axes.axisbelow":True,"axes.grid.axis":"y","legend.frameon":False})
    def save(fig,name,title,note):
        fig.text(.065,.91,title,fontsize=16,weight="bold")
        fig.text(.065,.04,note,fontsize=9,color="#405b75")
        fig.tight_layout(rect=(.035,.1,.99,.87),w_pad=2)
        fig.savefig(root/(name+".png"),dpi=160)
        plt.close(fig)

    fig,axes=plt.subplots(1,2,figsize=(10,5),sharey=True)
    for ax,noise,title in zip(axes,NOISES,["机器声","模拟风噪"]):
        ax.set_title(title,loc="left",weight="bold")
        series=[[100*np.mean([r["cer"] for r in a if (r["noise"],r["nominal_db"],r["denoise"])==
                             (noise,db,flag)]) for db in dbs] for flag in (False,True)]
        for i,(ys,label,col,marker) in enumerate(zip(series,["降噪关","降噪开"],[blue,green],["o","s"])):
            ax.plot(range(4),ys,lw=2.1,color=col,marker=marker,ms=6,label=label)
            for j,y in enumerate(ys):
                high=(i==1) if abs(y-series[1-i][j])<1e-6 else y>series[1-i][j]
                ax.annotate(f"{y:.2f}",(j,y),xytext=(0,8 if high else -15),textcoords="offset points",
                            color=col,ha="center",fontsize=9)
        ax.set_xticks(range(4),["原声","10 dB","5 dB","0 dB"])
        ax.set_xlim(-.24,3.24)
        ax.set_ylim(-.35,max(axes[0].get_ylim()[1],max(map(max,series))*1.22))
    axes[0].set_ylabel("逐句平均字错率（%）")
    axes[0].legend(loc="upper left",ncol=2,fontsize=10)
    save(fig,"01_CER","A  |  两类噪声下的字错率",
         "每点 30 句，同一说话人。两图共享原声基线。横轴为混音设定值，字错率取拒识前的原始转写。")

    fig,axes=plt.subplots(1,2,figsize=(10,5))
    mx=max(5.,max(r["cer"] for r in a)*108)
    for ax,noise,title,col in zip(axes,NOISES,["机器声","模拟风噪"],[blue,green]):
        pts={(r["sid"],r["nominal_db"],r["denoise"]):r["cer"]*100 for r in a if r["noise"]==noise}
        pairs=[(v,pts[s,db,True]) for (s,db,f),v in pts.items() if not f and db is not None]
        counts=Counter(pairs)
        improved=sum(y<x for x,y in pairs)
        worse=sum(y>x for x,y in pairs)
        ax.plot([0,mx],[0,mx],color="#9daebe",ls="--")
        ax.scatter(*zip(*counts),s=[26+17*np.sqrt(v) for v in counts.values()],color=col,
                   linewidth=.6,edgecolors="white",alpha=.8,zorder=3)
        ax.set(xlim=(-mx*.08,mx),ylim=(-mx*.08,mx),xlabel="降噪关闭 CER（%）")
        ax.set_title(f"{title}    改善 {improved}    持平 {len(pairs)-improved-worse}    变差 {worse}",
                     fontsize=11,loc="left",weight="bold")
    axes[0].set_ylabel("降噪开启 CER（%）")
    save(fig,"02_pairs","A  |  同一句话开启降噪前后的变化",
         "每图 30 句 × 3 档噪声。虚线下方为改善，点的大小随重合次数增加。原声未计入。")

    fig,(ax,ax2)=plt.subplots(1,2,figsize=(10,5))
    groups=[[r for r in b if r["vad_end_ms"]==ms] for ms in [300,800]]
    ticks=["300 ms","800 ms"]
    for idx,(stat,title,col) in enumerate([("split","多段",blue),("missed","无输出",amber)]):
        values=[sum(r[stat] for r in g) for g in groups]
        bars=ax.bar(np.arange(2)+(idx-.5)*.31, np.array(values)*5,width=.29,color=col,label=title)
        ax.bar_label(bars,labels=[f"{n}/20" for n in values],padding=4,fontsize=10)
    ax.set_xticks([0,1],ticks)
    ax.set_ylim(0,max(45,ax.get_ylim()[1]*1.4))
    ax.set_ylabel("样本占比（%）")
    ax.legend(ncol=2,fontsize=10,loc="upper left")
    ax.set_title("每档同一批 20 句",loc="left",weight="bold")
    ax2.axhline(0,lw=1,ls="--",color="#8797ad")
    for i,g in enumerate(groups):
        rows=sorted([r for r in g if not r["missed"]],key=lambda r:r["latency_ms"])
        xs=np.linspace(-.17,.17,len(rows))+i
        for x,r in zip(xs,rows):
            ax2.scatter(x,r["latency_ms"],s=27,color=amber if r["short_tail"] else blue,alpha=.86)
            if r["latency_ms"]<0:
                ax2.annotate(r["sid"],(x,r["latency_ms"]),xytext=(7,2),textcoords="offset points",fontsize=9)
        if rows:
            mid=float(np.median([r["latency_ms"] for r in rows]))
            ax2.plot([i-.24,i+.24],[mid,mid],lw=2,color=ink)
            ax2.text(i+.27,mid,f"{mid:.0f}",fontsize=9,va="center")
    ax2.set_xticks([0,1],[f"{t}   n={sum(not r['missed'] for r in g)}" for t,g in zip(ticks,groups)])
    ax2.set(xlim=(-.4,1.64),ylabel="末次输出相对句尾的时间（ms）")
    ax2.set_title("实际有输出的句子",loc="left",weight="bold")
    save(fig,"03_VAD","B  |  判停设置与句子完整性",
         "右图横线为中位数。橙点的尾部环境声短于 1.2 秒。负数表示语音还没说完就已发出最后一条结果。")

    fig,ax=plt.subplots(figsize=(9,5))
    for cold in (False,True):
        for mode,label,col in zip(modes,["整句","分句"],[blue,green]):
            x=sorted(r["latency_ms"] for r in c if r["mode"]==mode and r["cold"]==cold)
            ax.step([0]+x,[0]+list(np.arange(1,len(x)+1)/len(x)),where="post",ls="--" if cold else "-",
                    lw=2,color=col,label=label+("冷启动" if cold else "热启动")+f"  n={len(x)}  P50 {np.median(x):.1f} ms")
    ax.set(xlabel="收到播报请求到首次写入声卡返回（ms）",ylabel="累计比例",xlim=(0,None))
    ax.legend(loc="lower right",fontsize=10)
    save(fig,"04_TTS","C  |  整句与分句的首次写入延迟",
         "热启动每种模式 15 句各重复 4 次。整句先测，分句后测。两组打开声卡的耗时不同，差值不能全归于分句。")

    fig,ax=plt.subplots(figsize=(9,5))
    for k,label,col,marker in zip(kinds,["仅取消","打断并替换","急停消息"],[blue,green,amber],["o","s","^"]):
        valid=[r for r in d if r["kind"]==k and r["interrupted"]]
        ax.scatter([r["trial"] for r in valid],[r["latency_ms"] for r in valid],
                   label=f"{label}   {len(valid)}/20",color=col,marker=marker,s=40,alpha=.85)
    ax.set_xticks([1,5,10,15,20])
    ax.set(xlabel="每类消息的试次编号",ylabel="消息注入至旧播放流停止（ms）",ylim=(0,None))
    ax.margins(y=.2)
    ax.legend(ncol=3,loc="upper center",bbox_to_anchor=(.5,1.17),fontsize=10)
    save(fig,"05_interrupt","D  |  本机消息打断",
         "仅测旧播放流停止。未接麦克风、rosbridge 或机器人，不能用来判断语音急停到仲裁锁定的耗时。")
    if echo:
        import json
        safe=[{k:r[k] for k in ("mode","condition","presentations","finals","false_triggers","false_estop")}
              for r in echo]
        (root/"echo.json").write_text(json.dumps(safe,indent=2)+"\n",encoding="utf-8")
    print(root)


if __name__=="__main__":
    main()
