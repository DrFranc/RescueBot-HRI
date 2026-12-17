"""W15 M6 safety interlock, conflict injection, and heartbeat disconnect benchmark.

Connects to a live rosbridge_websocket (ws://127.0.0.1:9090) and records real
end-to-end timings to CSV + JSON summary. Never fabricates data: real runs must
target the live M1+M6 WSL2 stack (data_source="real_rosbridge").
"""

from __future__ import annotations

import argparse
import csv
import json
import queue
import statistics
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
GUI_DIR = REPO_ROOT / "host_app" / "m6_gui"
for p in (str(REPO_ROOT), str(GUI_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from bridge_client import DEFAULT_ROSBRIDGE_URL, RosbridgeClient  # noqa: E402
from interfaces.validate_contract import validate  # noqa: E402


@dataclass
class TrialRecord:
    trial: int
    case: str
    passed: bool
    state_estop_ms: Optional[float]
    robot_stopped_ms: Optional[float]
    estop_reason: Optional[str]
    task_cmd_blocked: bool
    reset_ok: bool
    note: str = ""


def _wait_topic(
    client: RosbridgeClient,
    target_topic: str,
    predicate: Callable[[dict], bool],
    timeout_s: float = 4.0,
) -> Optional[dict]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            topic, data = client.incoming.get(timeout=0.05)
        except queue.Empty:
            continue
        if topic == target_topic and isinstance(data, dict):
            if target_topic.startswith(("/system/", "/hri/", "/hazard/")):
                validate(target_topic, data)
            if predicate(data):
                return data
    return None


def _wait_state(
    client: RosbridgeClient,
    predicate: Callable[[dict], bool],
    timeout_s: float = 4.0,
) -> Optional[dict]:
    return _wait_topic(client, "/system/state", predicate, timeout_s=timeout_s)


def _drain_incoming(client: RosbridgeClient) -> None:
    while True:
        try:
            client.incoming.get_nowait()
        except queue.Empty:
            break


def _percentile(values: List[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def run_benchmark(
    url: str,
    trials: int = 5,
    out_dir: Optional[Path] = None,
    data_source: str = "real_rosbridge",
) -> dict:
    client = RosbridgeClient(url=url, heartbeat_hz=5.0)
    client.start()
    records: List[TrialRecord] = []

    try:
        # Ensure initial healthy connection and IDLE state
        init = _wait_state(client, lambda s: not s["estop_locked"], timeout_s=5.0)
        if init is None:
            # Attempt reset if arbitrator was already in ESTOP with can_reset_estop
            cur = _wait_state(client, lambda s: True, timeout_s=2.0)
            if cur and cur.get("can_reset_estop"):
                client.send_gui_cmd("reset_estop", operator_confirm=True)
                init = _wait_state(client, lambda s: s["state"] == "IDLE", timeout_s=3.0)
        if init is None:
            raise RuntimeError(f"Could not reach healthy non-ESTOP state on {url}")

        for idx in range(1, trials + 1):
            # ----------------------------------------------------------
            # Case 1: GUI L0 ESTOP -> task_cmd blocked -> GUI reset
            # ----------------------------------------------------------
            _drain_incoming(client)
            client.send_gui_cmd("start_patrol", params={"zones": ["zone_A"]})
            _wait_state(client, lambda s: s["state"] in ("EXPLORING", "NAVIGATING"), timeout_s=2.0)

            t0 = time.monotonic()
            client.send_gui_cmd("estop")
            st = _wait_state(client, lambda s: s["state"] == "ESTOP" and s["estop_locked"], timeout_s=3.0)
            estop_ms = round((time.monotonic() - t0) * 1000.0, 2) if st else None
            stopped_st = (
                st
                if (st and st.get("robot_stopped"))
                else _wait_state(client, lambda s: s["state"] == "ESTOP" and s["robot_stopped"], timeout_s=3.0)
            )
            stopped_ms = round((time.monotonic() - t0) * 1000.0, 2) if stopped_st else None

            # Verify /hri/task_cmd CANNOT clear L0
            client.publish_json(
                "/hri/task_cmd",
                {
                    "schema_version": "1.0",
                    "task_id": f"bench-resume-{idx}",
                    "trace_id": f"bench-cmd-{idx}",
                    "source_role": "commander",
                    "action": "resume",
                    "params": {},
                    "validated": True,
                    "ttl_ms": 10000,
                    "reply_text": "尝试在急停锁定下恢复",
                    "sop_citations": [],
                    "ts_ms": int(time.time() * 1000),
                },
            )
            time.sleep(0.25)
            after_task = _wait_state(client, lambda s: True, timeout_s=1.0)
            blocked = bool(after_task and after_task["estop_locked"] and after_task["state"] == "ESTOP")

            # Verify explicit operator_confirm reset succeeds
            _wait_state(client, lambda s: s["can_reset_estop"], timeout_s=2.0)
            client.send_gui_cmd("reset_estop", operator_confirm=True)
            reset_st = _wait_state(client, lambda s: s["state"] == "IDLE" and not s["estop_locked"], timeout_s=3.0)
            reset_ok = reset_st is not None

            records.append(
                TrialRecord(
                    trial=idx,
                    case="l0_gui_estop_lock_and_reset",
                    passed=bool(st and blocked and reset_ok),
                    state_estop_ms=estop_ms,
                    robot_stopped_ms=stopped_ms,
                    estop_reason=st.get("estop_reason") if st else None,
                    task_cmd_blocked=blocked,
                    reset_ok=reset_ok,
                )
            )

            # ----------------------------------------------------------
            # Case 2: M3 Open_Palm L0 preempts L3 patrol
            # ----------------------------------------------------------
            _drain_incoming(client)
            client.send_gui_cmd("start_patrol", params={"zones": ["zone_A"]})
            _wait_state(client, lambda s: s["state"] in ("EXPLORING", "NAVIGATING"), timeout_s=2.0)

            t0 = time.monotonic()
            client.publish_json(
                "/hri/gesture_event",
                {
                    "schema_version": "1.0",
                    "event_id": f"bench-gest-{uuid.uuid4().hex[:8]}",
                    "gesture": "Open_Palm",
                    "confidence": 0.96,
                    "fsm_state": "ACTIVE",
                    "hold_ms": 120,
                    "ts_ms": int(time.time() * 1000),
                },
            )
            st = _wait_state(client, lambda s: s["state"] == "ESTOP" and s["estop_locked"], timeout_s=3.0)
            estop_ms = round((time.monotonic() - t0) * 1000.0, 2) if st else None
            stopped_st = (
                st
                if (st and st.get("robot_stopped"))
                else _wait_state(client, lambda s: s["state"] == "ESTOP" and s["robot_stopped"], timeout_s=3.0)
            )
            stopped_ms = round((time.monotonic() - t0) * 1000.0, 2) if stopped_st else None

            _wait_state(client, lambda s: s["can_reset_estop"], timeout_s=2.0)
            client.send_gui_cmd("reset_estop", operator_confirm=True)
            reset_st = _wait_state(client, lambda s: s["state"] == "IDLE" and not s["estop_locked"], timeout_s=3.0)
            reset_ok = reset_st is not None

            records.append(
                TrialRecord(
                    trial=idx,
                    case="l0_gesture_open_palm_preempts_l3",
                    passed=bool(st and st.get("estop_reason") == "gesture_open_palm" and reset_ok),
                    state_estop_ms=estop_ms,
                    robot_stopped_ms=stopped_ms,
                    estop_reason=st.get("estop_reason") if st else None,
                    task_cmd_blocked=True,
                    reset_ok=reset_ok,
                )
            )

        # --------------------------------------------------------------
        # Case 3: Cross-host heartbeat disconnect (>1000 ms -> L0)
        # --------------------------------------------------------------
        _drain_incoming(client)
        t0 = time.monotonic()
        client.set_heartbeat_enabled(False)
        st = _wait_state(
            client,
            lambda s: s["state"] == "ESTOP" and s.get("estop_reason") == "heartbeat_timeout",
            timeout_s=3.5,
        )
        disc_ms = round((time.monotonic() - t0) * 1000.0, 2) if st else None
        cannot_reset_while_down = bool(st and not st["can_reset_estop"])

        client.set_heartbeat_enabled(True)
        can_reset_after = _wait_state(client, lambda s: s["can_reset_estop"], timeout_s=3.0)
        reset_ok = False
        if can_reset_after:
            client.send_gui_cmd("reset_estop", operator_confirm=True)
            reset_ok = _wait_state(client, lambda s: s["state"] == "IDLE", timeout_s=3.0) is not None

        records.append(
            TrialRecord(
                trial=1,
                case="l0_heartbeat_disconnect",
                passed=bool(st and cannot_reset_while_down and reset_ok),
                state_estop_ms=disc_ms,
                robot_stopped_ms=None,
                estop_reason=st.get("estop_reason") if st else None,
                task_cmd_blocked=cannot_reset_while_down,
                reset_ok=reset_ok,
            )
        )

        # --------------------------------------------------------------
        # Case 4: Scenario D dual-object INTERACTING (M2 -> M6 -> M5 5-cond exit)
        # --------------------------------------------------------------
        _wait_state(client, lambda s: s["state"] == "IDLE" and s["robot_stopped"], timeout_s=3.0)
        _drain_incoming(client)
        target_id = f"V{uuid.uuid4().hex[:4].upper()}"
        t0 = time.monotonic()
        client.publish_json(
            "/hazard/detections",
            {
                "schema_version": "1.0",
                "event_id": f"bench-det-{uuid.uuid4().hex[:8]}",
                "target_id": target_id,
                "class_id": "victim_marker",
                "status": "confirmed",
                "review_reason": None,
                "map_xy": [3.85, 0.8],
                "score": 0.95,
                "pose_cue": "fallen",
                "evidence_path": f"C:/rescuebot_assets/evidence/{target_id}.jpg",
                "victim_audio_id": target_id,
                "interaction_state": "unvisited",
                "ts_ms": int(time.time() * 1000),
            },
        )
        req = _wait_topic(
            client,
            "/hri/victim_audio_req",
            lambda m: m.get("target_id") == target_id,
            timeout_s=3.0,
        )
        enter_ms = round((time.monotonic() - t0) * 1000.0, 2) if req else None
        st_inter = _wait_state(
            client,
            lambda s: s["state"] == "INTERACTING" and s.get("active_target_id") == target_id,
            timeout_s=2.0,
        )

        # Wrong trace_id MUST be ignored
        client.publish_json(
            "/hri/task_cmd",
            {
                "schema_version": "1.0",
                "task_id": f"bench-vic-bad-{target_id}",
                "trace_id": "wrong-session-id",
                "source_role": "victim_sim",
                "action": "update_victim_record",
                "params": {"target_id": target_id, "clues": ["stale"], "interaction_state": "responded"},
                "validated": True,
                "ttl_ms": 10000,
                "reply_text": "stale",
                "sop_citations": [],
                "ts_ms": int(time.time() * 1000),
            },
        )
        time.sleep(0.2)
        still_inter = _wait_state(client, lambda s: True, timeout_s=1.0)
        stale_blocked = bool(still_inter and still_inter["state"] == "INTERACTING")

        # Matching 5-condition update exits INTERACTING back to IDLE
        exited = False
        if req is not None:
            client.publish_json(
                "/hri/task_cmd",
                {
                    "schema_version": "1.0",
                    "task_id": f"bench-vic-ok-{target_id}",
                    "trace_id": req["session_id"],
                    "source_role": "victim_sim",
                    "action": "update_victim_record",
                    "params": {
                        "target_id": target_id,
                        "clues": ["听到呼救回应"],
                        "interaction_state": "responded",
                    },
                    "validated": True,
                    "ttl_ms": 10000,
                    "reply_text": "已更新台账",
                    "sop_citations": [],
                    "ts_ms": int(time.time() * 1000),
                },
            )
            exited = _wait_state(client, lambda s: s["state"] == "IDLE", timeout_s=3.0) is not None

        records.append(
            TrialRecord(
                trial=1,
                case="scenario_d_dual_object_interacting",
                passed=bool(req and st_inter and stale_blocked and exited),
                state_estop_ms=enter_ms,
                robot_stopped_ms=None,
                estop_reason=None,
                task_cmd_blocked=stale_blocked,
                reset_ok=exited,
            )
        )
    finally:
        client.stop()

    l0_gui_ms = [r.state_estop_ms for r in records if r.case == "l0_gui_estop_lock_and_reset" and r.state_estop_ms is not None]
    l0_gest_ms = [r.state_estop_ms for r in records if r.case == "l0_gesture_open_palm_preempts_l3" and r.state_estop_ms is not None]
    hb_disc_ms = [r.state_estop_ms for r in records if r.case == "l0_heartbeat_disconnect" and r.state_estop_ms is not None]

    summary = {
        "data_source": data_source,
        "url": url,
        "trials": trials,
        "total_cases": len(records),
        "passed_cases": sum(1 for r in records if r.passed),
        "pass_rate_pct": round(100.0 * sum(1 for r in records if r.passed) / max(1, len(records)), 1),
        "gui_estop_ms": {
            "p50": _percentile(l0_gui_ms, 50),
            "p95": _percentile(l0_gui_ms, 95),
            "max": round(max(l0_gui_ms), 2) if l0_gui_ms else None,
            "mean": round(statistics.mean(l0_gui_ms), 2) if l0_gui_ms else None,
        },
        "gesture_estop_ms": {
            "p50": _percentile(l0_gest_ms, 50),
            "p95": _percentile(l0_gest_ms, 95),
            "max": round(max(l0_gest_ms), 2) if l0_gest_ms else None,
            "mean": round(statistics.mean(l0_gest_ms), 2) if l0_gest_ms else None,
        },
        "heartbeat_disconnect_ms": hb_disc_ms[0] if hb_disc_ms else None,
        "records": [asdict(r) for r in records],
    }

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = out_dir / "m6_bench_trials.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(asdict(records[0]).keys()))
            writer.writeheader()
            for r in records:
                writer.writerow(asdict(r))
        (out_dir / "m6_bench_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run M6 W15 safety & conflict benchmark against live rosbridge")
    parser.add_argument("--url", default=DEFAULT_ROSBRIDGE_URL, help="rosbridge WebSocket URL")
    parser.add_argument("--trials", type=int, default=5, help="number of repetitions per L0 conflict case")
    parser.add_argument("--out-dir", type=Path, default=Path("experiments/m6_system/w15_run"), help="output directory")
    parser.add_argument(
        "--self-check-stub",
        action="store_true",
        help="run against local_stub_server ONLY for script self-check (tagged as stub_self_check, not real data)",
    )
    args = parser.parse_args()

    stub = None
    url = args.url
    source = "real_rosbridge"
    if args.self_check_stub:
        from local_stub_server import LocalRosbridgeStub

        stub = LocalRosbridgeStub(host="127.0.0.1", port=0, enable_synthetic_media=False)
        stub.start()
        url = f"ws://127.0.0.1:{stub.actual_port}"
        source = "stub_self_check"

    try:
        summary = run_benchmark(url=url, trials=args.trials, out_dir=args.out_dir, data_source=source)
        print(
            f"[M6 Bench] source={summary['data_source']} passed={summary['passed_cases']}/{summary['total_cases']} "
            f"({summary['pass_rate_pct']}%) | gui_estop_p50={summary['gui_estop_ms']['p50']} ms | "
            f"gesture_estop_p50={summary['gesture_estop_ms']['p50']} ms | "
            f"hb_disconnect={summary['heartbeat_disconnect_ms']} ms"
        )
    finally:
        if stub is not None:
            stub.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
