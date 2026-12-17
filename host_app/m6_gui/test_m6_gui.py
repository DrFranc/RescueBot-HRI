"""Stage 1 unit and local WebSocket loopback tests for M6 GUI & 5 Hz heartbeat."""

from __future__ import annotations

import queue
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GUI_DIR = Path(__file__).resolve().parent
for p in (str(REPO_ROOT), str(GUI_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from interfaces.validate_contract import validate  # noqa: E402
from bridge_client import (  # noqa: E402
    DisasterLedger,
    MetricsLogger,
    RosbridgeClient,
    build_gui_cmd,
    build_heartbeat_payload,
    resolve_evidence_path,
)
from local_stub_server import LocalRosbridgeStub  # noqa: E402


class TestM6GuiContracts(unittest.TestCase):
    def test_heartbeat_and_gui_cmd_match_official_contract(self) -> None:
        hb = build_heartbeat_payload(seq=1, client_id="host_bridge")
        validate("/system/heartbeat", hb)

        for cmd in ("estop", "pause", "resume", "return_home", "start_patrol", "navigate_to"):
            payload = build_gui_cmd(cmd=cmd, params={})
            validate("/hri/gui_cmd", payload)

        # reset_estop MUST fail without operator_confirm=True
        with self.assertRaises(ValueError):
            build_gui_cmd(cmd="reset_estop", operator_confirm=False)
        reset_payload = build_gui_cmd(cmd="reset_estop", operator_confirm=True)
        validate("/hri/gui_cmd", reset_payload)

        # confirm_target MUST require target_id and boolean human_verified
        with self.assertRaises(ValueError):
            build_gui_cmd(cmd="confirm_target", params={"target_id": "V01"})
        confirm_payload = build_gui_cmd(
            cmd="confirm_target",
            params={"target_id": "V01", "human_verified": True},
        )
        validate("/hri/gui_cmd", confirm_payload)

    def test_disaster_ledger_updates_only_on_validated_victim_record(self) -> None:
        ledger = DisasterLedger()
        ledger.apply_detection(
            {
                "schema_version": "1.0",
                "event_id": "det-1",
                "target_id": "V01",
                "class_id": "victim_marker",
                "status": "confirmed",
                "review_reason": None,
                "map_xy": [3.85, 0.8],
                "score": 0.94,
                "pose_cue": "fallen",
                "evidence_path": "C:/rescuebot_assets/evidence/V01.jpg",
                "victim_audio_id": "V01",
                "interaction_state": "unvisited",
                "ts_ms": 1764912000000,
            }
        )
        self.assertEqual(ledger.entries["V01"].interaction_state, "unvisited")

        # Unvalidated update MUST be ignored
        res = ledger.apply_task_cmd(
            {
                "schema_version": "1.0",
                "task_id": "t-1",
                "trace_id": "vic-V01-01",
                "source_role": "victim_sim",
                "action": "update_victim_record",
                "params": {"target_id": "V01", "clues": ["不应更新"], "interaction_state": "responded"},
                "validated": False,
                "ttl_ms": 10000,
                "reply_text": "bad",
                "sop_citations": [],
                "ts_ms": 1764912005000,
            }
        )
        self.assertIsNone(res)
        self.assertEqual(ledger.entries["V01"].interaction_state, "unvisited")

        # Validated update updates clues (string[]) and interaction_state
        res = ledger.apply_task_cmd(
            {
                "schema_version": "1.0",
                "task_id": "t-2",
                "trace_id": "vic-V01-01",
                "source_role": "victim_sim",
                "action": "update_victim_record",
                "params": {
                    "target_id": "V01",
                    "clues": ["听到呼救回应", "请求协助"],
                    "interaction_state": "responded",
                },
                "validated": True,
                "ttl_ms": 10000,
                "reply_text": "已更新",
                "sop_citations": [],
                "ts_ms": 1764912006000,
            }
        )
        self.assertIsNotNone(res)
        self.assertEqual(ledger.entries["V01"].interaction_state, "responded")
        self.assertEqual(ledger.entries["V01"].clues, ["听到呼救回应", "请求协助"])

        # Transient needs_review(map_xy=None) MUST NOT wipe out an already confirmed coordinate
        ledger.apply_detection(
            {
                "schema_version": "1.0",
                "event_id": "det-2",
                "target_id": "V01",
                "class_id": "victim_marker",
                "status": "needs_review",
                "review_reason": "invalid_depth",
                "map_xy": None,
                "score": 0.45,
                "pose_cue": "unknown",
                "evidence_path": "C:/rescuebot_assets/evidence/V01.jpg",
                "victim_audio_id": "V01",
                "interaction_state": "unvisited",
                "ts_ms": 1764912007000,
            }
        )
        self.assertEqual(ledger.entries["V01"].status, "confirmed")
        self.assertEqual(ledger.entries["V01"].map_xy, [3.85, 0.8])
        self.assertEqual(ledger.entries["V01"].interaction_state, "responded")

    def test_publish_json_includes_rosbridge_type_field(self) -> None:
        src = (GUI_DIR / "bridge_client.py").read_text(encoding="utf-8")
        self.assertIn('"type": "std_msgs/msg/String"', src)

    def test_resolve_evidence_path_and_metrics_logger(self) -> None:
        import tempfile

        p_wsl = resolve_evidence_path("/mnt/c/rescuebot_assets/evidence/V01.jpg")
        self.assertEqual(p_wsl, Path("C:/rescuebot_assets/evidence/V01.jpg"))
        p_win = resolve_evidence_path("C:/rescuebot_assets/evidence/V01.jpg")
        self.assertEqual(p_win, Path("C:/rescuebot_assets/evidence/V01.jpg"))
        p_rel = resolve_evidence_path("evidence/V01.jpg", assets_dir=Path("C:/rescuebot_assets"))
        self.assertEqual(p_rel, Path("C:/rescuebot_assets/evidence/V01.jpg"))

        with tempfile.TemporaryDirectory() as tmp:
            jsonl_path = Path(tmp) / "m6_metrics.jsonl"
            logger = MetricsLogger(jsonl_path=jsonl_path)
            logger.write(
                {
                    "schema_version": "1.0",
                    "gazebo_rtf": 0.99,
                    "bridge_rtt_ms": 2.1,
                    "host_ram_pct": 74.0,
                    "host_cpu_pct": 35.0,
                    "wsl_ram_mb": 1600.0,
                    "m2_fps": 8.0,
                    "m3_fps": None,
                    "m3_p95_ms": None,
                    "m4_asr_rtf": None,
                    "node_health": {"m1_sim_nav": True, "m2_vision": True},
                    "ts_ms": 1764912000000,
                }
            )
            self.assertTrue(jsonl_path.is_file())
            csv_path = jsonl_path.with_suffix(".csv")
            self.assertTrue(csv_path.is_file())
            csv_lines = csv_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(csv_lines), 2)
            self.assertIn("gazebo_rtf", csv_lines[0])
            self.assertIn("0.99", csv_lines[1])


class TestRosbridgeLoopback(unittest.TestCase):
    def _wait_for_state(self, client: RosbridgeClient, predicate, timeout_s: float = 3.0) -> dict:
        deadline = time.monotonic() + timeout_s
        last_state: dict = {}
        while time.monotonic() < deadline:
            try:
                topic, data = client.incoming.get(timeout=0.1)
            except queue.Empty:
                continue
            if topic == "/system/state" and isinstance(data, dict):
                validate("/system/state", data)
                last_state = data
                if predicate(data):
                    return data
        self.fail(f"Timed out waiting for /system/state condition; last={last_state}")

    def test_end_to_end_estop_reset_and_heartbeat_disconnect(self) -> None:
        stub = LocalRosbridgeStub(host="127.0.0.1", port=0, enable_synthetic_media=False)
        stub.start()
        client = RosbridgeClient(url=f"ws://127.0.0.1:{stub.actual_port}", heartbeat_hz=5.0)
        client.start()
        try:
            # 1. Initial healthy IDLE state via 5 Hz host_bridge heartbeat
            state = self._wait_for_state(client, lambda s: s["state"] == "IDLE")
            self.assertFalse(state["estop_locked"])

            # 2. GUI estop triggers L0 lock
            client.send_gui_cmd("estop")
            state = self._wait_for_state(
                client, lambda s: s["state"] == "ESTOP" and s["estop_locked"] and s["can_reset_estop"]
            )
            self.assertEqual(state["estop_reason"], "gui_estop")

            # 3. GUI reset_estop with operator_confirm=True unlocks back to IDLE
            client.send_gui_cmd("reset_estop", operator_confirm=True)
            state = self._wait_for_state(client, lambda s: s["state"] == "IDLE" and not s["estop_locked"])
            self.assertEqual(state["safety_level"], "NONE")

            # 4. Pausing host_bridge heartbeat > 1.0 s triggers L0 heartbeat_timeout
            client.set_heartbeat_enabled(False)
            state = self._wait_for_state(
                client,
                lambda s: s["state"] == "ESTOP" and s["estop_reason"] == "heartbeat_timeout",
                timeout_s=3.0,
            )
            self.assertTrue(state["estop_locked"])
            self.assertFalse(state["can_reset_estop"])
        finally:
            client.stop()
            stub.stop()


if __name__ == "__main__":
    unittest.main()
