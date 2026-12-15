"""Summarize one M4 JSONL and optional rosbridge/GUI captures without exporting text."""
import argparse
import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from common import ASSETS, sha
from m6_arbitrator.arbitrator_core import ESTOP_VOICE_KEYWORDS

KST = timezone(timedelta(hours=9))
AUDIO = ("budget_timeout", "budget_overrun", "ptt_blocked", "cache_hit", "cache_miss")
BRIDGE = ("bridge_reconnect", "bridge_ready", "bridge_error")
STATES = {"IDLE", "INTERACTING", "ESTOP", "NAVIGATING", "RETURNING", "PAUSED", "EXPLORING"}
TERMINAL = {"responded", "no_response"}


def latest_log(root):
    paths = list(root.glob("*/m4-*.jsonl"))
    if not paths:
        raise FileNotFoundError("未找到彩排日志，请指定 M4 的 JSONL 文件")
    return max(paths, key=lambda p: (p.stat().st_mtime_ns, p.name))


def records(path):
    with path.open(encoding="utf-8-sig") as stream:
        for index, line in enumerate(stream, 1):
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{path.name} 第 {index} 行应为 JSON 对象")
                yield row


def session(sid, target, role, stamp=""):
    for value in (sid, target or "none"):
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]*", value):
            raise ValueError("无法安全导出会话或目标编号")
    return dict(session_id=sid, target_id=target or "", role=role, request_ts_ms=stamp,
                outcome="unfinished", final_count=0, elapsed_ms="", audio_status="",
                **dict.fromkeys((*AUDIO, *BRIDGE), 0), segment_gap_ms="", stream_open_ms="",
                voice_estop=False, published_ms="", m6_locked_ms="", observed_lock_ms="", lock_delta_ms="", cross_clock_delta_ms="",
                lock_match="", m6_states="", ledger_cmd="", gui_ledger="")


def append_value(row, key, value):
    row[key] = f"{row[key]};{value}" if row[key] != "" else str(value)


def m4_sessions(path):
    rows, current, active = [], {}, None
    totals, runs, modes = Counter(), set(), set()
    for event in records(path):
        name = event.get("event")
        totals[name] += 1
        runs.add(event.get("run_id"))
        params = event.get("params", {})
        modes.add("dry-run" if params.get("dry_run") else "bridge" if params.get("bridge") else "unknown")
        label = event.get("label", "").removesuffix("/response") if event.get("label") else ""
        sid = event.get("session_id") or label
        row = current.get(sid)
        if name == "request":
            active = session(sid, event["target_id"], "victim_sim", event["ts_ms"])
            current[sid] = active
            rows.append(active)
        elif name == "superseded" and active:
            active["outcome"] = "superseded"
            active = None
        elif name in BRIDGE and active:
            active[name] += 1
            if name == "bridge_reconnect":
                active["outcome"] = "disconnected"
                active = None
        elif name in ("abort_inquiry", "audio_error") and row is active and active:
            active["outcome"] = name
            active = None
        elif name in AUDIO and row:
            row[name] += 1
        elif name in ("segment_gap", "stream_open") and row is active and active:
            key = "gap_ms" if name == "segment_gap" else "open_ms"
            append_value(row, name+"_ms", f"{float(event[key]):.3f}".rstrip("0").rstrip("."))
        elif name == "final_published":
            msg = event["payload"]
            if msg.get("is_final") is not True:
                continue
            sid, role = msg["session_id"], msg["source_role"]
            if role not in ("commander", "victim_sim"):
                raise ValueError("无法识别角色")
            target = msg.get("target_id") or ""
            row = current.get(sid)
            if not row or row["target_id"] != target or row["role"] != role:
                row = session(sid, target, role)
                if role != "commander":
                    row["outcome"] = "orphan"
                rows.append(row)
                current[sid] = row
            status = msg["audio_status"]
            if status not in ("ok", "timeout_no_response", "low_snr_rejected"):
                raise ValueError("无法识别终态")
            append_value(row, "audio_status", status)
            row["final_count"] += 1
            if row["final_count"] > 1:
                row["outcome"] = "duplicate"
                continue
            if row["outcome"] == "unfinished":
                row["outcome"] = "complete"
            if row is active:
                active = None
            if role == "victim_sim" and event.get("elapsed_ms") is not None:
                row["elapsed_ms"] = round(float(event["elapsed_ms"]), 3)
            row["published_ms"] = event.get("published_ms", "")
            row["voice_estop"] = role == "commander" and status == "ok" and any(
                k in msg.get("text", "").lower() for k in ESTOP_VOICE_KEYWORDS)
    if len(runs) != 1 or len(modes) != 1 or not (rows or any(totals[k] for k in BRIDGE)):
        raise ValueError("缺少有效 M4 事件或混有不同轮次")
    return rows, totals, modes.pop()


def align(rows, path, gui=False):
    """State messages lack trace_id. Use captured request boundaries and voice ASR IDs."""
    def unique(sid, target=None, timestamp=None):
        matches = [r for r in rows if r["session_id"] == sid and
                   (not target or r["target_id"] == target) and
                   (timestamp is None or r["request_ts_ms"] == timestamp)]
        return matches[0] if len(matches) == 1 else None

    active = voice = None
    was_locked = False
    for record in records(path):
        topic = record.get("topic")
        msg = record.get("payload", record.get("msg", record))
        if isinstance(msg, dict) and isinstance(msg.get("data"), str):
            msg = json.loads(msg["data"])
        if not isinstance(msg, dict):
            continue
        sid = msg.get("session_id") or msg.get("trace_id") or record.get("trace_id") or record.get("session_id")
        params = msg.get("params") or {}
        target = msg.get("target_id") or params.get("target_id") or msg.get("active_target_id")
        if topic == "/hri/victim_audio_req" or "inquiry_text" in msg:
            active = unique(sid, target, msg.get("ts_ms"))
        elif msg.get("action") == "update_victim_record":
            row = unique(sid, target)
            if (row and target and msg.get("validated") is True and msg.get("source_role") == "victim_sim"
                    and params.get("interaction_state") in TERMINAL):
                row["ledger_cmd"] = params["interaction_state"]
        elif gui and msg.get("interaction_state") in TERMINAL and target:
            row = unique(sid, target)
            if row and msg.get("validated", True) is True:
                row["gui_ledger"] = msg["interaction_state"]
        elif msg.get("source_role") == "commander" and msg.get("is_final") is True:
            voice = unique(sid)
            if msg.get("voice_estop") is False or msg.get("audio_status", "ok") != "ok":
                voice = None
        elif msg.get("state") in STATES:
            state = msg["state"]
            row = unique(sid, target, msg.get("request_ts_ms")) if sid else active
            if row and (not target or row["target_id"] == target):
                prev = row["m6_states"]
                if prev.split("> ")[-1] != state:
                    row["m6_states"] = (prev+"> " if prev else "")+state
            if state != "INTERACTING":
                active = None
            locked = state == "ESTOP" and msg.get("estop_locked") is True
            if locked and not was_locked:
                cmd = unique(sid) if sid else voice
                if (cmd and cmd["voice_estop"] and cmd["final_count"] == 1 and
                        msg.get("estop_reason") == "voice_estop" and not cmd["lock_match"]):
                    if not cmd["m6_states"]:
                        cmd["m6_states"] = "ESTOP"
                    observed = record.get("observed_ms")
                    remote = msg.get("ts_ms")
                    published = cmd["published_ms"]
                    cmd["lock_match"] = "session_id" if sid else "asr_then_state"
                    # Never fill a missing observer timestamp with a WSL clock.
                    if type(observed) is int:
                        cmd["observed_lock_ms"] = observed
                        if type(published) is int:
                            cmd["lock_delta_ms"] = observed - published
                    if type(remote) is int:
                        cmd["m6_locked_ms"] = remote
                        if type(published) is int:
                            cmd["cross_clock_delta_ms"] = remote - published
                voice = None
            was_locked = locked


def summarize(path, root, m6=None, gui=None):
    observer = path.parent/"observer.jsonl"
    if m6 is None and observer.is_file():
        m6 = observer
    inputs = {k:v for k,v in (("M4",path), ("M6",m6), ("GUI",gui)) if v}
    hashes = {k:sha(v) for k,v in inputs.items()}
    rows, totals, mode = m4_sessions(path)
    if m6:
        align(rows, m6, gui=(m6 == gui))
    if gui and gui != m6:
        align(rows, gui, gui=True)
    if any(sha(v)!=hashes[k] for k,v in inputs.items()):
        raise ValueError("日志仍在写入，请先结束本次采集")
    out = root/datetime.now(KST).strftime("%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True)
    fields = list(session("example", None, "commander"))
    with (out/"summary.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["mode", *fields])
        writer.writeheader()
        writer.writerows(dict(mode=mode, **row) for row in rows)
    params=next(records(path)).get("params",{})
    case=params.get("rehearsal_case","unspecified")
    if case not in {"normal","lowsnr","missing","unspecified"}:
        case="unspecified"
    title = "离线 dry-run 模拟" if mode == "dry-run" else "桥接采集" if mode == "bridge" else "来源待核对"
    md = [f"# M4 彩排记录 · {title}", "", f"样本模式 {case}，会话数 {len(rows)}，辅助日志 M6 {'有' if m6 else '无'}，GUI {'有' if gui else '无'}。",
          "", "全程事件数 " + "，".join(f"{k}={totals[k]}" for k in BRIDGE), "",
          "空白表示无对应证据。请求耗时按 M4 本机单调时钟计算，单位毫秒。complete 仅代表一条最终句，放行情况见 audio_status。",
          "ptt_blocked 按丢弃的音频块数统计。开流、分段间隔按发生顺序列出。重连按请求进行期间统计，空闲时的重连只计入全程。",
          "M6 无会话标识的状态按观察到的请求与目标顺序关联，记录到首次退出交互为止。",
          "台账指令来自有效的 update_victim_record。GUI 实际入账需另有带标识的台账记录。",
          "主值 lock_delta_ms 取首次观察到语音急停锁定的 observed_ms 减 published_ms，使用同一 Windows 时钟，含 M6 状态发布周期和桥接往返。没有本机观察时间时留空。cross_clock_delta_ms 使用 WSL 消息时间，仅供参考。",
          "asr_then_state 依赖旁路观察到的指挥员会话和后续 voice_estop 状态顺序，不能确认因果。重复标识无法唯一匹配时留空。"]
    for heading, cols in [
        ("会话", ["session_id","target_id","request_ts_ms","outcome","final_count","elapsed_ms","audio_status"]),
        ("音频与连接", ["session_id","request_ts_ms",*AUDIO,"segment_gap_ms","stream_open_ms","bridge_reconnect"]),
        ("联调", ["session_id","request_ts_ms","m6_states","ledger_cmd","gui_ledger","voice_estop","published_ms",
                    "observed_lock_ms","lock_delta_ms","m6_locked_ms","cross_clock_delta_ms","lock_match"])]:
        md.extend(["",f"## {heading}","", "|"+"|".join(("lock_delta_ms（同一 Windows 时钟，含 M6 状态发布周期和桥接往返）" if k=="lock_delta_ms" else k) for k in cols)+"|","|"+ "---|"*len(cols)])
        md.extend("|"+"|".join(str(r[k]) for k in cols)+"|" for r in rows)
    md.extend(["", "## 输入文件 SHA-256", ""])
    md.extend(f"- {k} `{digest}`" for k,digest in hashes.items())
    (out/"summary.md").write_text("\n".join(md)+"\n", encoding="utf8")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path, nargs="?", help="M4 JSONL, defaults to latest rehearsal")
    p.add_argument("--m6", type=Path, help="JSONL, defaults to sibling observer.jsonl")
    p.add_argument("--gui", type=Path, help="GUI JSONL with trace_id or session_id")
    args = p.parse_args()
    root = ASSETS/"m4_live"
    path = args.log or latest_log(root)
    print("M4", path)
    out = summarize(path, root, args.m6, args.gui)
    print(out/"summary.csv")
    print(out/"summary.md")


if __name__ == "__main__":
    main()
