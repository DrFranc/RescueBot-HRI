"""O1/O2/O3. No audio device; only the plots and aggregate tables go in Git."""
from collections import Counter
import json
from statistics import median
import numpy as np
from rapidfuzz.distance import Levenshtein
from common import HERE, ASSETS, Trace, read_rows, sha
from asr_engine import Engine
from audio_io import load_wav, victim_file
from preflight import outside_ms
from run_asr_bench import norm
from tts_engine import INQUIRY, pieces, synthesize

DEST = HERE/"results"
LOGS = ASSETS/"m4_logs"
BASE = LOGS/"victim-check-20261215-221615-17d2987e.jsonl"


def save(name, rows, notes, log):
    payload = dict(raw_log=log.path.name, baseline=BASE.name, commit=log.meta["commit"],
                   acoustic_measurement=False, rows=rows)
    (DEST/(name+".json")).write_text(json.dumps(payload, indent=2, ensure_ascii=False,
                                                allow_nan=False)+"\n", encoding="utf-8")
    notes.extend(["", f"原始事件见本机 m4_logs/{log.path.name}。"])
    (DEST/(name+".md")).write_text("\n".join(notes)+"\n", encoding="utf-8")


def historical(target, digest):
    live = victim_file(target)
    for candidate in [live, *(live.parent/"archive").glob("*/"+live.name)]:
        if candidate.is_file() and sha(candidate)==digest:
            return candidate
    raise FileNotFoundError(f"Missing original {target} for baseline {digest}")


def baseline():
    finals = {r["payload"]["target_id"]: r["elapsed_ms"]/1000 for r in read_rows(BASE, "final_published")}
    data = {r["target"]: r["pcm_seconds"] for r in read_rows(BASE, "offline_result")}
    for r in read_rows(BASE, "source"):
        historical(r["target"],r["sha256"])
    return finals, data


def rate_control(engine, log, overhead, v01):
    notes = ["# 询问语速与尾部静音", "", "**PCM 时长为合成结果，不含真实声卡开销。**",
             f"每档完整合成 10 次，分四段。预计总耗时取询问 PCM 中位数 + V01 {v01:.2f} 秒 + "
             f"旧版模拟声卡单次剩余开销 {overhead*1000:.2f} ms（{BASE.name}）。",
             "用同一套 VAD 和 SenseVoice 识别合成音频。CER 按原文归一化后计算，仅作可懂度代理。"
             "重复合成同一句无法代表听者差异。分段合成耗时为各段中位数，包含首轮初始化样本。", "",
             "|语速|裁尾|PCM 秒|分段合成 ms|平均 CER|预计秒|超过 11 秒|",
             "|---:|---|---:|---|---:|---:|---|"]
    out = []
    ref = norm(INQUIRY)
    for rate in (0, 2, 4):
        for trim in (False, True):
            rows = []
            for rep in range(10):
                times = []
                def capture(ev, **kw):
                    log(ev, **kw)
                    times.append(kw["synth_ms"])
                label = f"{rate}-{int(trim)}-{rep+1}"
                audio = np.concatenate([synthesize(piece, inquiry=True, rate=rate, trim=trim,
                                                    log=capture, label=label)
                                        for piece in pieces(INQUIRY, "split")])
                rec = engine.file(audio)
                cer = Levenshtein.distance(ref, norm("".join(rec.segments)))/len(ref)
                row = dict(rate=rate, trim=trim, rep=rep+1, pcm_s=len(audio)/16000,
                           synth_ms=times, cer=cer, status=rec.status)
                rows.append(row)
                log("O1", **row)
            durations = [r["pcm_s"] for r in rows]
            sec = median(durations)
            s = [round(median(v), 3) for v in zip(*(r["synth_ms"] for r in rows))]
            cer = sum(r["cer"] for r in rows)/len(rows)
            total = sec+v01+overhead
            out.append(dict(rate=rate, trim=trim, n=len(rows), pcm_s=sec,
                            pcm_range_s=[min(durations), max(durations)], segment_median_ms=s,
                            mean_cer=cer, estimated_s=total, over_11=total>11))
            notes.append(f"|{rate}|{'开' if trim else '关'}|{sec:.4f}|{' / '.join(map(str,s))}"
                         f"|{cer:.2%}|{total:.4f}|{'是' if total>11 else '否'}|")
            print(notes[-1], flush=True)
    save("inquiry_rate", out, notes, log)
    return out[-1]["pcm_s"]


def pad_control(engine, log):
    notes = ["# 语音前环境声长度对照", "",
             "每条以未裁剪文件首次检测的 VAD 起点作近似锚点。仅从开头丢弃样本，结尾不动，"
             "不补零。重跑 VAD 后的区间外总时长含末尾，可能与前置长度不同。"
             "每格 5 次重复同一音频。SNR 缺失表示无可用估计，不是 0 dB。",
             "", "|录音|保留前段 ms|实测 VAD 区间 ms|区间外 ms|SNR 中位 dB|状态与次数|",
             "|---|---:|---|---:|---:|---|"]
    out = []
    for target in ("V01", "V02"):
        source = next(r for r in read_rows(BASE, "source") if r["target"]==target)
        path = historical(target,source["sha256"])
        raw = load_wav(path)
        captured = []
        def observe(event, **kw):
            log(event, **kw)
            if event == "vad_end":
                captured.append(kw["intervals"])
        engine.log = observe
        engine.file(raw)
        anchor = int(captured[-1][0][0])
        log("anchor", target=target, vad_start_ms=anchor, sha256=sha(path))
        for kept in (0, 25, 50, 100, 200, anchor):
            cut = (anchor-kept)*16
            assert cut >= 0
            x = raw[cut:]
            rows = []
            for i in range(5):
                rec = engine.file(x)
                spans = captured[-1]
                row = dict(target=target, kept_ms=kept, rep=i+1, vad_ms=spans,
                           outside_ms=outside_ms(x, spans), snr_db=rec.snr_db, status=rec.status)
                rows.append(row)
                log("O2", **row)
            db = [r["snr_db"] for r in rows if r["snr_db"] is not None]
            statuses = dict(Counter(r["status"] for r in rows))
            intervals = sorted({json.dumps(r["vad_ms"]) for r in rows})
            outside = sorted({r["outside_ms"] for r in rows})
            out.append(dict(target=target, kept_ms=kept, n=len(rows), statuses=statuses,
                            intervals_ms=[json.loads(t) for t in intervals], outside_ms=outside,
                            median_db=median(db) if db else None, unavailable=len(rows)-len(db)))
            notes.append(f"|{target}|{kept}|{' / '.join(intervals)}|{','.join(map(str,outside))}"
                         f"|{median(db) if db else '缺失'}|{statuses}|")
            print(notes[-1], flush=True)
        engine.log = log
    save("pad_control", out, notes, log)


def plot(seconds, overhead, finals, pcm):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family":"Microsoft YaHei", "axes.unicode_minus":False})
    fig, ax = plt.subplots(figsize=(9,5.1))
    fig.subplots_adjust(left=.11,right=.95,bottom=.2,top=.84)
    x = np.linspace(.5,7,200)
    y = x + seconds + overhead
    ax.axhspan(11,13, color="#fce9e4")
    ax.grid(axis="y", color="#dfebed")
    ax.plot(x,y, color="#116882", linewidth=2.7)
    for lim, c, label in [(11,"#a33c27","11 秒预算"),(10.5,"#906315","10.5 秒验收线")]:
        ax.axhline(lim,color=c,ls="--",lw=1.2)
        ax.text(.65,lim+.07,label,color=c,fontsize=10)
    for target, actual in finals.items():
        d = pcm[target][1]
        ax.scatter(d, actual, s=77, color="#004760",edgecolor="white",zorder=4)
        ax.annotate(f"{target}   {d:.2f} s → {actual:.2f} s",(d,actual),xytext=(10,-17),
                    textcoords="offset points", color="#004760", fontsize=10)
    ax.set(xlabel="回应录音长度（秒）", ylabel="请求到最终句的预计耗时（秒）",
           xlim=(.5,7), ylim=(5.5,13))
    ax.spines[["top","right"]].set_visible(False)
    fig.text(.11,.91,"模拟声卡下的被困人员回应时间预算", fontsize=16, weight="bold",color="#132e3e")
    fig.text(.11,.043,f"曲线采用询问 {seconds:.3f} 秒与 V01 单次额外开销 {overhead:.3f} 秒。"
             "圆点为历史模拟回放，各 1 次。未计入真实设备及传输延迟。", fontsize=9,color="#415869")
    fig.savefig(DEST/"budget.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    finals, pcm = baseline()
    overhead = finals["V01"] - sum(pcm["V01"])
    log = Trace(LOGS, "cpu", {"baseline":BASE.name,"denoise":True,"mic":False,"speaker":False}, "controls")
    print(log.path, flush=True)
    engine = Engine("cpu", log)
    seconds = rate_control(engine, log, overhead, pcm["V01"][1])
    pad_control(engine, log)
    plot(seconds, overhead, finals, pcm)
