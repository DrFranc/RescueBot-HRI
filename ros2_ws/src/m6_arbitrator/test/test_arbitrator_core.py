"""Stage 1 unit tests for M6 ArbitratorCore with lightweight sensor/Nav2/heartbeat stubs."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
PKG_ROOT = Path(__file__).resolve().parents[1]
for p in (str(REPO_ROOT), str(PKG_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from interfaces.validate_contract import validate  # noqa: E402
from m6_arbitrator.arbitrator_core import (  # noqa: E402
    ArbitratorConfig,
    ArbitratorCore,
    NavGoalTracker,
    SCHEMA_VERSION,
)


class FakeClock:
    def __init__(self, mono: float = 100.0, epoch_ms: int = 1764912000000) -> None:
        self.mono = mono
        self.epoch_ms = epoch_ms

    def advance(self, seconds: float) -> None:
        self.mono += seconds
        self.epoch_ms += int(round(seconds * 1000))


def make_clear_scan(dist_m: float = 2.0) -> tuple[list[float], float, float]:
    # 360 rays covering [0, 2*pi) like TurtleBot3 LaserScan
    n = 360
    return [dist_m] * n, 0.0, (2.0 * math.pi) / n


def make_front_obstacle_scan(front_dist_m: float = 0.18, side_dist_m: float = 2.0) -> tuple[list[float], float, float]:
    n = 360
    ranges = [side_dist_m] * n
    ranges[0] = front_dist_m  # 0 deg (straight ahead)
    return ranges, 0.0, (2.0 * math.pi) / n


class TestArbitratorCore(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.core = ArbitratorCore(
            config=ArbitratorConfig(zones_path=REPO_ROOT / "interfaces" / "zones.json"),
            monotonic_fn=lambda: self.clock.mono,
            time_ms_fn=lambda: self.clock.epoch_ms,
        )
        self._feed_healthy_inputs()

    def _feed_healthy_inputs(self, linear_x: float = 0.0, angular_z: float = 0.0, dist_m: float = 2.0) -> None:
        ranges, amin, ainc = make_clear_scan(dist_m)
        self.core.on_scan(ranges, amin, ainc)
        self.core.on_odom(linear_x, angular_z)
        self.core.on_heartbeat(
            {
                "schema_version": SCHEMA_VERSION,
                "client_id": "host_bridge",
                "seq": 1,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.core.set_nav_action_available(True)

    def _assert_state_and_metrics_valid(self) -> dict:
        state = self.core.build_state_payload()
        metrics = self.core.build_metrics_payload()
        validate("/system/state", state)
        validate("/system/metrics", metrics)
        return state

    def test_l0_open_palm_lock_blocks_task_cmd_and_requires_gui_reset(self) -> None:
        # Start patrol first
        out = self.core.on_task_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": "task-001",
                "trace_id": "cmd-001",
                "source_role": "commander",
                "action": "start_patrol",
                "params": {"zones": ["zone_A", "zone_B"], "return_after": True},
                "validated": True,
                "ttl_ms": 10000,
                "reply_text": "开始巡检",
                "sop_citations": [],
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "EXPLORING")
        self.assertEqual(out.nav_commands[0].kind, "send_goal")

        # Trigger L0 via M3 Open_Palm
        out = self.core.on_gesture_event(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gest-001",
                "gesture": "Open_Palm",
                "confidence": 0.96,
                "fsm_state": "ACTIVE",
                "hold_ms": 120,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "ESTOP")
        self.assertTrue(self.core.estop_locked)
        self.assertEqual(self.core.estop_reason, "gesture_open_palm")
        self.assertEqual(self.core.safety_level, "L0")
        self.assertTrue(any(c.kind == "cancel" for c in out.nav_commands))
        for msg in out.messages:
            validate(msg.topic, msg.payload)

        # /cmd_vel_safe must be zero even if /cmd_vel_nav is non-zero
        self.core.on_nav_cmd_vel(0.5, 0.3)
        vel = self.core.compute_safe_cmd_vel()
        self.assertEqual((vel.linear_x, vel.angular_z), (0.0, 0.0))

        # /hri/task_cmd CANNOT unlock L0
        out = self.core.on_task_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": "task-002",
                "trace_id": "cmd-002",
                "source_role": "commander",
                "action": "resume",
                "params": {},
                "validated": True,
                "ttl_ms": 10000,
                "reply_text": "尝试恢复",
                "sop_citations": [],
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(out.rejected_reason, "estop_locked")
        self.assertTrue(self.core.estop_locked)

        # GUI reset without operator_confirm=True MUST fail
        out = self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-001",
                "cmd": "reset_estop",
                "params": {},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(out.rejected_reason, "operator_confirm_required")
        self.assertTrue(self.core.estop_locked)

        # GUI reset with operator_confirm=True and healthy conditions unlocks to IDLE
        state = self._assert_state_and_metrics_valid()
        self.assertTrue(state["can_reset_estop"])
        out = self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-002",
                "cmd": "reset_estop",
                "params": {},
                "operator_confirm": True,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertFalse(self.core.estop_locked)
        self.assertEqual(self.core.state, "IDLE")
        self.assertEqual(self.core.safety_level, "NONE")
        self._assert_state_and_metrics_valid()

    def test_l0_heartbeat_timeout_and_non_host_bridge_isolation(self) -> None:
        # Advance 0.8 s and send only m3_gesture heartbeat (NOT host_bridge)
        self.clock.advance(0.8)
        ranges, amin, ainc = make_clear_scan(2.0)
        self.core.on_scan(ranges, amin, ainc)
        self.core.on_odom(0.0, 0.0)
        self.core.on_heartbeat(
            {
                "schema_version": SCHEMA_VERSION,
                "client_id": "m3_gesture",
                "seq": 2,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.core.tick_watchdogs()
        self.assertFalse(self.core.estop_locked)

        # Advance another 0.3 s -> host_bridge elapsed 1.1 s > 1.0 s -> L0 ESTOP
        self.clock.advance(0.3)
        self.core.on_scan(ranges, amin, ainc)
        self.core.on_odom(0.0, 0.0)
        out = self.core.tick_watchdogs()
        self.assertTrue(self.core.estop_locked)
        self.assertEqual(self.core.estop_reason, "heartbeat_timeout")
        self.assertFalse(self.core.can_reset_estop())
        self.assertTrue(any(c.kind == "cancel" for c in out.nav_commands))
        self._assert_state_and_metrics_valid()

    def test_l0_sensor_node_fault_timeout(self) -> None:
        # Keep host_bridge heartbeat alive, let /scan and /odom go stale > 1.0 s
        self.clock.advance(0.6)
        self.core.on_heartbeat(
            {
                "schema_version": SCHEMA_VERSION,
                "client_id": "host_bridge",
                "seq": 2,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.clock.advance(0.5)
        self.core.on_heartbeat(
            {
                "schema_version": SCHEMA_VERSION,
                "client_id": "host_bridge",
                "seq": 3,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.core.tick_watchdogs()
        self.assertTrue(self.core.estop_locked)
        self.assertEqual(self.core.estop_reason, "node_fault")
        self.assertFalse(self.core.can_reset_estop())
        self._assert_state_and_metrics_valid()

    def test_l0_voice_estop_rules(self) -> None:
        # Intermediate ASR (is_final=False) MUST NOT trigger ESTOP
        self.core.on_asr_text(
            {
                "schema_version": SCHEMA_VERSION,
                "session_id": "cmd-01",
                "source_role": "commander",
                "target_id": None,
                "text": "急停",
                "confidence": 0.9,
                "is_final": False,
                "is_barge_in": False,
                "audio_status": "ok",
                "snr_db": 18.0,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertFalse(self.core.estop_locked)

        # victim_sim ASR MUST NOT trigger ESTOP
        self.core.on_asr_text(
            {
                "schema_version": SCHEMA_VERSION,
                "session_id": "vic-01",
                "source_role": "victim_sim",
                "target_id": "V01",
                "text": "急停",
                "confidence": 0.9,
                "is_final": True,
                "is_barge_in": False,
                "audio_status": "ok",
                "snr_db": 18.0,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertFalse(self.core.estop_locked)

        # commander + is_final=True MUST trigger L0 ESTOP
        self.core.on_asr_text(
            {
                "schema_version": SCHEMA_VERSION,
                "session_id": "cmd-01",
                "source_role": "commander",
                "target_id": None,
                "text": "紧急停止",
                "confidence": 0.95,
                "is_final": True,
                "is_barge_in": True,
                "audio_status": "ok",
                "snr_db": 18.0,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertTrue(self.core.estop_locked)
        self.assertEqual(self.core.estop_reason, "voice_estop")
        self._assert_state_and_metrics_valid()

    def test_l1_forward_obstacle_clamps_positive_linear_x_only(self) -> None:
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-nav-1",
                "cmd": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "NAVIGATING")

        # Inject front obstacle at 0.18 m (< 0.25 m)
        ranges, amin, ainc = make_front_obstacle_scan(0.18)
        self.core.on_scan(ranges, amin, ainc)
        self.assertEqual(self.core.safety_level, "L1")

        # Forward linear_x clamped to 0.0, angular_z preserved for safe in-place turn
        self.core.on_nav_cmd_vel(0.25, 0.4)
        vel = self.core.compute_safe_cmd_vel()
        self.assertEqual(vel.linear_x, 0.0)
        self.assertAlmostEqual(vel.angular_z, 0.4)

        # Reverse linear_x allowed
        self.core.on_nav_cmd_vel(-0.1, 0.0)
        vel = self.core.compute_safe_cmd_vel()
        self.assertAlmostEqual(vel.linear_x, -0.1)
        self._assert_state_and_metrics_valid()

    def test_task_cmd_runtime_filters_unvalidated_and_expired(self) -> None:
        # validated=False rejected
        out = self.core.on_task_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": "t-bad-1",
                "trace_id": "c-1",
                "source_role": "commander",
                "action": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "validated": False,
                "ttl_ms": 10000,
                "reply_text": "rejected",
                "sop_citations": [],
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(out.rejected_reason, "unvalidated_task_rejected")
        self.assertEqual(self.core.state, "IDLE")

        # Expired TTL rejected
        out = self.core.on_task_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": "t-bad-2",
                "trace_id": "c-2",
                "source_role": "commander",
                "action": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "validated": True,
                "ttl_ms": 1000,
                "reply_text": "expired",
                "sop_citations": [],
                "ts_ms": self.clock.epoch_ms - 5000,
            }
        )
        self.assertEqual(out.rejected_reason, "expired_ttl")
        self.assertEqual(self.core.state, "IDLE")

    def test_dual_object_interacting_entry_and_5_condition_exit(self) -> None:
        # Start navigating
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-nav-2",
                "cmd": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        # Robot is moving -> not yet stopped
        self.core.on_odom(0.2, 0.0)
        self.assertFalse(self.core.robot_stopped)

        # Confirmed victim V01 detected
        out = self.core.on_detection(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "det-001",
                "target_id": "V01",
                "class_id": "victim_marker",
                "status": "confirmed",
                "review_reason": None,
                "map_xy": [3.5, 0.8],
                "score": 0.95,
                "pose_cue": "fallen",
                "evidence_path": "C:/rescuebot_assets/evidence/V01.jpg",
                "victim_audio_id": "V01",
                "interaction_state": "unvisited",
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertNotEqual(self.core.state, "INTERACTING")  # still moving

        # Robot stops for 0.5 s -> enters INTERACTING and emits /hri/victim_audio_req
        self.core.on_odom(0.0, 0.0)
        self.clock.advance(0.55)
        self._feed_healthy_inputs(linear_x=0.0, angular_z=0.0)
        out = self.core.on_odom(0.0, 0.0)
        # Note: _feed_healthy_inputs already called on_odom which triggered _enter_interacting
        self.assertEqual(self.core.state, "INTERACTING")
        self.assertEqual(self.core.active_target_id, "V01")
        session_id = self.core.active_session_id
        self.assertIsNotNone(session_id)

        # Wrong trace_id MUST NOT exit INTERACTING
        out = self.core.on_task_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": "t-vic-wrong",
                "trace_id": "vic-V01-99",
                "source_role": "victim_sim",
                "action": "update_victim_record",
                "params": {"target_id": "V01", "clues": ["呼救"], "interaction_state": "responded"},
                "validated": True,
                "ttl_ms": 10000,
                "reply_text": "stale",
                "sop_citations": [],
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(out.rejected_reason, "session_or_target_mismatch")
        self.assertEqual(self.core.state, "INTERACTING")

        # Matching 5 conditions exits INTERACTING and resumes NAVIGATING
        out = self.core.on_task_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": "t-vic-ok",
                "trace_id": session_id,
                "source_role": "victim_sim",
                "action": "update_victim_record",
                "params": {"target_id": "V01", "clues": ["听到呼救"], "interaction_state": "responded"},
                "validated": True,
                "ttl_ms": 10000,
                "reply_text": "已更新台账",
                "sop_citations": [],
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "NAVIGATING")
        self.assertIsNone(self.core.active_target_id)
        self.assertTrue(any(c.kind == "send_goal" for c in out.nav_commands))
        self._assert_state_and_metrics_valid()

    def test_interacting_protection_timeout_exits_safely(self) -> None:
        # Hold stopped >= 0.5 s first
        self.clock.advance(0.6)
        self._feed_healthy_inputs(0.0, 0.0)
        self.assertTrue(self.core.robot_stopped)

        out = self.core.on_detection(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "det-002",
                "target_id": "V02",
                "class_id": "victim_marker",
                "status": "confirmed",
                "review_reason": None,
                "map_xy": [2.5, 3.3],
                "score": 0.91,
                "pose_cue": "unknown",
                "evidence_path": "C:/rescuebot_assets/evidence/V02.jpg",
                "victim_audio_id": "V02",
                "interaction_state": "unvisited",
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "INTERACTING")
        # Validate emitted /hri/victim_audio_req against official contract
        req_msgs = [m for m in out.messages if m.topic == "/hri/victim_audio_req"]
        self.assertEqual(len(req_msgs), 1)
        validate("/hri/victim_audio_req", req_msgs[0].payload)

        # Advance 13.5 s (> 8000 ms + 5000 ms) while keeping watchdogs healthy
        for _ in range(27):
            self.clock.advance(0.5)
            self._feed_healthy_inputs(0.0, 0.0)
            self.core.tick_watchdogs()

        self.assertEqual(self.core.state, "IDLE")
        self.assertIsNone(self.core.active_target_id)
        self._assert_state_and_metrics_valid()

    def test_nav_goal_tracker_races_and_aborted_fallback(self) -> None:
        tracker = NavGoalTracker()

        # Goal #1 accepted
        prev, seq1 = tracker.begin_send_goal()
        self.assertIsNone(prev)
        h1 = object()
        self.assertEqual(
            tracker.on_goal_response(seq1, h1, True, estop_locked=False, state="NAVIGATING"),
            "accepted",
        )
        self.assertIs(tracker.active_goal_handle, h1)

        # L2 preempts with Goal #2 -> returns h1 to cancel; old CANCELED callback MUST NOT clear h2
        prev, seq2 = tracker.begin_send_goal()
        self.assertIs(prev, h1)
        h2 = object()
        self.assertEqual(
            tracker.on_goal_response(seq2, h2, True, estop_locked=False, state="RETURNING"),
            "accepted",
        )
        self.assertEqual(tracker.on_goal_result(seq1, NavGoalTracker.STATUS_CANCELED), "ignored_stale")
        self.assertIs(tracker.active_goal_handle, h2)

        # In-flight Goal #3 when L0 ESTOP fires before goal_response -> MUST cancel immediately
        prev, seq3 = tracker.begin_send_goal()
        self.assertIs(prev, h2)
        self.assertIsNone(tracker.begin_cancel())  # ESTOP cancels in-flight seq3
        h3 = object()
        self.assertEqual(
            tracker.on_goal_response(seq3, h3, True, estop_locked=True, state="ESTOP"),
            "cancel_stale_or_unsafe",
        )
        self.assertIsNone(tracker.active_goal_handle)

        # Active goal ABORTED -> tracker reports 'failed' and ArbitratorCore falls back to IDLE
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-nav-abort",
                "cmd": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "NAVIGATING")
        prev, seq4 = tracker.begin_send_goal()
        h4 = object()
        self.assertEqual(
            tracker.on_goal_response(seq4, h4, True, estop_locked=False, state="NAVIGATING"),
            "accepted",
        )
        self.assertEqual(tracker.on_goal_result(seq4, 6), "failed")  # STATUS_ABORTED = 6
        out = self.core.on_nav_goal_failed("nav2_status_6")
        self.assertTrue(out.state_changed)
        self.assertEqual(self.core.state, "IDLE")
        self.assertIsNone(self.core.active_task_id)
        self._assert_state_and_metrics_valid()

    def test_interacting_pause_and_l2_preemption_boundaries(self) -> None:
        # Start navigating while moving, detect V01 -> pending_target queued
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-nav-p1",
                "cmd": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.core.on_odom(0.2, 0.0)
        det_v01 = {
            "schema_version": SCHEMA_VERSION,
            "event_id": "det-v01",
            "target_id": "V01",
            "class_id": "victim_marker",
            "status": "confirmed",
            "review_reason": None,
            "map_xy": [3.5, 0.8],
            "score": 0.94,
            "pose_cue": "fallen",
            "evidence_path": "C:/rescuebot_assets/evidence/V01.jpg",
            "victim_audio_id": "V01",
            "interaction_state": "unvisited",
            "ts_ms": self.clock.epoch_ms,
        }
        self.core.on_detection(det_v01)

        # Pause MUST clear pending_target so stopping during PAUSED does NOT enter INTERACTING
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-pause-1",
                "cmd": "pause",
                "params": {},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "PAUSED")
        self.core.on_odom(0.0, 0.0)
        self.clock.advance(0.6)
        self._feed_healthy_inputs(0.0, 0.0)
        self.assertEqual(self.core.state, "PAUSED")

        # Detection arriving during PAUSED MUST be ignored
        self.core.on_detection(det_v01)
        self.assertEqual(self.core.state, "PAUSED")

        # Resume -> stopped -> detection enters INTERACTING for V01
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-resume-1",
                "cmd": "resume",
                "params": {},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.core.on_detection(det_v01)
        self.assertEqual(self.core.state, "INTERACTING")
        self.assertEqual(self.core.active_target_id, "V01")

        # V02 detection arriving while INTERACTING with V01 MUST NOT overwrite V01
        det_v02 = dict(det_v01, event_id="det-v02", target_id="V02", victim_audio_id="V02")
        self.core.on_detection(det_v02)
        self.assertEqual(self.core.active_target_id, "V01")

        # L2 return_home preempting INTERACTING MUST clear active_target_id & session & deadline
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-ret-1",
                "cmd": "return_home",
                "params": {},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "RETURNING")
        self.assertIsNone(self.core.active_target_id)
        self.assertIsNone(self.core.active_session_id)
        self._assert_state_and_metrics_valid()

    def test_l1_safety_level_preserved_across_l2_l3_transitions(self) -> None:
        # Activate L1 obstacle (< 0.25 m)
        ranges, amin, ainc = make_front_obstacle_scan(0.18)
        self.core.on_scan(ranges, amin, ainc)
        self.assertEqual(self.core.safety_level, "L1")

        # L2 navigate_to while L1 active MUST keep safety_level == "L1"
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-nav-l1",
                "cmd": "navigate_to",
                "params": {"zone_id": "zone_A"},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertEqual(self.core.state, "NAVIGATING")
        self.assertEqual(self.core.safety_level, "L1")

        # Once obstacle clears, safety_level restores to L2
        clear_ranges, amin, ainc = make_clear_scan(2.0)
        self.core.on_scan(clear_ranges, amin, ainc)
        self.assertEqual(self.core.safety_level, "L2")
        self._assert_state_and_metrics_valid()

    def test_nav_action_startup_grace_and_runtime_fault(self) -> None:
        fresh_clock = FakeClock(mono=50.0)
        fresh_core = ArbitratorCore(
            config=ArbitratorConfig(zones_path=REPO_ROOT / "interfaces" / "zones.json"),
            monotonic_fn=lambda: fresh_clock.mono,
            time_ms_fn=lambda: fresh_clock.epoch_ms,
        )
        ranges, amin, ainc = make_clear_scan(2.0)
        fresh_clock.advance(0.2)
        fresh_core.on_scan(ranges, amin, ainc)
        fresh_core.on_odom(0.0, 0.0)
        fresh_core.on_heartbeat(
            {"schema_version": SCHEMA_VERSION, "client_id": "host_bridge", "seq": 1, "ts_ms": fresh_clock.epoch_ms}
        )
        # At t=0.2s (within 1.0s startup grace), Nav2 not ready yet MUST NOT fault
        out = fresh_core.set_nav_action_available(False)
        self.assertFalse(fresh_core.estop_locked)
        self.assertEqual(out.messages, [])
        fresh_core.tick_watchdogs()
        self.assertFalse(fresh_core.estop_locked)

        # At t=1.2s (> 1.0s startup grace), still unavailable -> triggers L0 node_fault with TTS
        fresh_clock.advance(1.0)
        fresh_core.on_scan(ranges, amin, ainc)
        fresh_core.on_odom(0.0, 0.0)
        fresh_core.on_heartbeat(
            {"schema_version": SCHEMA_VERSION, "client_id": "host_bridge", "seq": 2, "ts_ms": fresh_clock.epoch_ms}
        )
        out = fresh_core.set_nav_action_available(False)
        self.assertTrue(fresh_core.estop_locked)
        self.assertEqual(fresh_core.estop_reason, "node_fault")
        self.assertTrue(any(m.topic == "/hri/tts_text" for m in out.messages))

    def test_open_space_all_inf_scan_allows_estop_reset(self) -> None:
        # Trigger GUI estop first
        self.core.on_gui_cmd(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": "gui-estop-inf",
                "cmd": "estop",
                "params": {},
                "operator_confirm": False,
                "ts_ms": self.clock.epoch_ms,
            }
        )
        self.assertTrue(self.core.estop_locked)

        # Open Gazebo area where every LaserScan ray is +inf
        inf_ranges = [math.inf] * 360
        self.core.on_scan(inf_ranges, 0.0, (2.0 * math.pi) / 360.0, range_min=0.12, range_max=3.5)
        self.assertEqual(self.core.min_lidar_dist_m, 3.5)
        self.assertTrue(self.core.can_reset_estop())
        state = self._assert_state_and_metrics_valid()
        self.assertTrue(state["can_reset_estop"])

    def test_node_steady_time_and_wsl_launcher_hygiene(self) -> None:
        node_src = (PKG_ROOT / "m6_arbitrator" / "arbitrator_node.py").read_text(encoding="utf-8")
        self.assertIn("ClockType.STEADY_TIME", node_src)
        self.assertEqual(node_src.count("clock=self._steady_clock"), 3)
        self.assertIn("self._apply_step(self.core.set_nav_action_available(", node_src)
        self.assertIn("gazebo_rtf=self._sample_gazebo_rtf()", node_src)

        sh_bytes = (PKG_ROOT / "scripts" / "run_m6_wsl.sh").read_bytes()
        self.assertNotIn(b"\r", sh_bytes, "run_m6_wsl.sh must use LF line endings for WSL2 bash")
        sh_text = sh_bytes.decode("utf-8")
        self.assertIn("set +u\nsource /opt/ros/humble/setup.bash\nset -u", sh_text)
        self.assertIn("install/m6_arbitrator", sh_text)

    def test_m2_vision_health_and_fps_in_metrics(self) -> None:
        metrics0 = self.core.build_metrics_payload()
        validate("/system/metrics", metrics0)
        self.assertFalse(metrics0["node_health"]["m2_vision"])
        self.assertIsNone(metrics0["m2_fps"])

        det = {
            "schema_version": SCHEMA_VERSION,
            "event_id": "det-fps-1",
            "target_id": "H01",
            "class_id": "hazard_fire",
            "status": "confirmed",
            "review_reason": None,
            "map_xy": [1.0, 1.0],
            "score": 0.9,
            "pose_cue": "unknown",
            "evidence_path": "/mnt/c/rescuebot_assets/evidence/H01.jpg",
            "victim_audio_id": None,
            "interaction_state": "unvisited",
            "ts_ms": self.clock.epoch_ms,
        }
        self.core.on_detection(det)
        self.clock.advance(0.2)
        self.core.on_detection(dict(det, event_id="det-fps-2"))
        metrics1 = self.core.build_metrics_payload()
        validate("/system/metrics", metrics1)
        self.assertTrue(metrics1["node_health"]["m2_vision"])
        self.assertAlmostEqual(metrics1["m2_fps"], 5.0, places=1)


if __name__ == "__main__":
    unittest.main()
