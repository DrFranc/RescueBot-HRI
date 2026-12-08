"""Pure-Python 7-state multimodal arbitrator and 4-level safety interlock core.

Zero rclpy dependency so Stage 1 unit tests and Windows local demo stubs can run
identically to the WSL2 ROS 2 Humble node.
"""

from __future__ import annotations

import json
import math
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

SCHEMA_VERSION = "1.0"

VALID_STATES = (
    "IDLE",
    "EXPLORING",
    "NAVIGATING",
    "INTERACTING",
    "PAUSED",
    "RETURNING",
    "ESTOP",
)

MOTION_STATES = ("EXPLORING", "NAVIGATING", "RETURNING")

ESTOP_VOICE_KEYWORDS = (
    "急停",
    "紧急停止",
    "立刻停止",
    "马上停止",
    "紧急制动",
    "emergency stop",
    "e-stop",
)

DEFAULT_INQUIRY_TEXT = (
    "这里是救援探测机器人，请问您能听到吗？需要什么帮助，周围环境是否安全？"
)


def compact_json(payload: dict) -> str:
    """Serialize custom business payloads per CONTRACT.md §2.2."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _wrap_angle_rad(angle: float) -> float:
    """Wrap any angle in radians into [-pi, pi]."""
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def compute_forward_min_lidar_dist(
    ranges: List[float],
    angle_min: float,
    angle_increment: float,
    range_min: float = 0.01,
    range_max: float = 30.0,
    half_angle_deg: float = 35.0,
) -> Optional[float]:
    """Compute minimum valid range within forward sector [-half_angle_deg, +half_angle_deg].

    In open Gazebo areas where all forward rays are +inf or > range_max, clamp to
    range_max so reset readiness does not falsely mark an open space as unsafe.
    """
    if not ranges:
        return None
    half_rad = math.radians(half_angle_deg)
    best: Optional[float] = None
    saw_far_clear = False
    for idx, dist in enumerate(ranges):
        angle = _wrap_angle_rad(angle_min + idx * angle_increment)
        if not (-half_rad <= angle <= half_rad):
            continue
        if isinstance(dist, bool) or not isinstance(dist, (int, float)):
            continue
        if math.isnan(dist):
            continue
        if (math.isinf(dist) and dist > 0) or dist > range_max:
            saw_far_clear = True
            continue
        if dist < range_min:
            continue
        if best is None or dist < best:
            best = float(dist)
    if best is not None:
        return best
    if saw_far_clear and math.isfinite(range_max) and range_max > 0:
        return float(range_max)
    return None


class NavGoalTracker:
    """Sequence-numbered Nav2 goal lifecycle tracker preventing stale-callback races."""

    STATUS_SUCCEEDED = 4
    STATUS_CANCELED = 5

    def __init__(self) -> None:
        self.goal_seq: int = 0
        self.active_goal_handle: Any = None
        self.active_goal_seq: int = 0

    def begin_cancel(self) -> Any:
        """Invalidate any in-flight goal and return active handle to cancel (if any)."""
        self.goal_seq += 1
        handle = self.active_goal_handle
        self.active_goal_handle = None
        self.active_goal_seq = 0
        return handle

    def begin_send_goal(self) -> Tuple[Any, int]:
        """Return (previous_handle_to_cancel, new_goal_seq)."""
        prev_handle = self.active_goal_handle
        self.active_goal_handle = None
        self.active_goal_seq = 0
        self.goal_seq += 1
        return prev_handle, self.goal_seq

    def on_goal_response(
        self,
        seq: int,
        goal_handle: Any,
        accepted: bool,
        estop_locked: bool,
        state: str,
    ) -> str:
        """Evaluate send_goal_async response.

        Returns:
          - 'accepted': handle stored as active; caller should attach result callback
          - 'cancel_stale_or_unsafe': caller MUST immediately cancel goal_handle
          - 'rejected': current goal was rejected; caller should fall back cleanly
          - 'ignored_stale': old goal failed/rejected after being superseded
        """
        if goal_handle is None or not accepted:
            return "rejected" if seq == self.goal_seq else "ignored_stale"
        if seq != self.goal_seq or estop_locked or state not in MOTION_STATES:
            return "cancel_stale_or_unsafe"
        self.active_goal_handle = goal_handle
        self.active_goal_seq = seq
        return "accepted"

    def on_goal_result(self, seq: int, status: Optional[int]) -> str:
        """Evaluate get_result_async completion while ignoring stale handles."""
        if seq != self.active_goal_seq:
            return "ignored_stale"
        self.active_goal_handle = None
        self.active_goal_seq = 0
        if status == self.STATUS_SUCCEEDED:
            return "succeeded"
        if status == self.STATUS_CANCELED:
            return "canceled"
        return "failed"


@dataclass
class ArbitratorConfig:
    """Contract-aligned timing and safety thresholds (CONTRACT.md §5 & §8)."""

    l1_stop_dist_m: float = 0.25
    l1_forward_half_angle_deg: float = 35.0
    heartbeat_timeout_s: float = 1.0
    sensor_timeout_s: float = 1.0
    stopped_hold_s: float = 0.5
    stopped_linear_eps: float = 0.02
    stopped_angular_eps: float = 0.05
    victim_inquiry_timeout_ms: int = 8000
    victim_protection_extra_ms: int = 5000
    zones_path: Optional[Path] = None


@dataclass
class NavCommand:
    """Action request emitted by ArbitratorCore for the ROS 2 Nav2 client."""

    kind: str  # "send_goal" | "cancel"
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0
    reason: str = ""


@dataclass
class OutgoingMessage:
    """Custom JSON topic message emitted by ArbitratorCore."""

    topic: str
    payload: dict


@dataclass
class PendingTarget:
    """Confirmed victim target queued for dual-object interaction."""

    target_id: str
    victim_audio_id: str
    map_xy: Tuple[float, float]


@dataclass
class Velocity2D:
    linear_x: float = 0.0
    angular_z: float = 0.0


@dataclass
class StepOutput:
    """Side effects produced by handling an event or periodic tick."""

    state_changed: bool = False
    nav_commands: List[NavCommand] = field(default_factory=list)
    messages: List[OutgoingMessage] = field(default_factory=list)
    rejected_reason: Optional[str] = None


class ArbitratorCore:
    """Deterministic 7-state multimodal arbitrator with strict L0 > L1 > L2 > L3 interlock."""

    def __init__(
        self,
        config: Optional[ArbitratorConfig] = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        time_ms_fn: Callable[[], int] = lambda: int(time.time() * 1000),
    ) -> None:
        self.cfg = config or ArbitratorConfig()
        self._mono = monotonic_fn
        self._time_ms = time_ms_fn

        now_mono = self._mono()
        self._start_mono = now_mono

        # Core 7-state FSM fields
        self.state: str = "IDLE"
        self.prev_state: str = "IDLE"
        self._base_safety_level: str = "NONE"
        self.safety_level: str = "NONE"
        self.estop_locked: bool = False
        self.estop_reason: Optional[str] = None
        self.active_task_id: Optional[str] = None
        self.active_target_id: Optional[str] = None
        self.active_session_id: Optional[str] = None

        # Pre-pause / pre-interaction resume context
        self._resume_state: Optional[str] = None
        self._waypoint_queue: Deque[Tuple[float, float, float]] = deque()
        self._return_after_patrol: bool = False
        self._current_goal: Optional[Tuple[float, float, float]] = None

        # Sensor / velocity state
        self.min_lidar_dist_m: Optional[float] = None
        self._nav_cmd_vel = Velocity2D()
        self._odom_vel = Velocity2D()
        self._stopped_since_mono: Optional[float] = None
        self.robot_stopped: bool = False

        # Monotonic watchdogs (immune to Gazebo /clock pause or jump)
        self._last_host_hb_mono: Optional[float] = None
        self._last_scan_mono: Optional[float] = None
        self._last_odom_mono: Optional[float] = None
        self._nav_action_available: bool = False
        self._nav_ever_ready: bool = False
        self._client_heartbeats: Dict[str, float] = {}
        self._last_m2_det_mono: Optional[float] = None
        self._m2_det_stamps: Deque[float] = deque(maxlen=128)

        # Dual-object interaction tracking
        self._pending_target: Optional[PendingTarget] = None
        self._visited_targets: set[str] = set()
        self._session_seq: int = 0
        self._interacting_deadline_mono: Optional[float] = None

        # Idempotency caches
        self._seen_event_ids: Deque[str] = deque(maxlen=256)
        self._seen_event_set: set[str] = set()

        # Telemetry / latency tracking
        self.last_estop_response_ms: Optional[float] = None
        self._extra_metrics: Dict[str, Optional[float]] = {
            "gazebo_rtf": None,
            "bridge_rtt_ms": None,
            "host_ram_pct": None,
            "host_cpu_pct": None,
            "wsl_ram_mb": None,
            "m2_fps": None,
            "m3_fps": None,
            "m3_p95_ms": None,
            "m4_asr_rtf": None,
        }

        # Shared zones configuration
        self.zones_data: dict = self._load_zones(self.cfg.zones_path)

    # ------------------------------------------------------------------
    # Zones loading & lookup
    # ------------------------------------------------------------------
    def _load_zones(self, explicit_path: Optional[Path]) -> dict:
        candidates: List[Path] = []
        if explicit_path is not None:
            candidates.append(Path(explicit_path))
        here = Path(__file__).resolve()
        for parent in here.parents:
            candidates.append(parent / "interfaces" / "zones.json")
        for path in candidates:
            if path.is_file():
                try:
                    return json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
        return {
            "schema_version": "1.0",
            "map_frame": "map",
            "bounds_xy": {"min_x": -5.0, "max_x": 5.0, "min_y": -5.0, "max_y": 5.0},
            "home": {"name": "起始安全区", "x": 0.0, "y": 0.0, "yaw": 0.0},
            "zones": {},
        }

    def is_in_bounds(self, x: float, y: float) -> bool:
        bounds = self.zones_data.get("bounds_xy", {})
        min_x = bounds.get("min_x", -math.inf)
        max_x = bounds.get("max_x", math.inf)
        min_y = bounds.get("min_y", -math.inf)
        max_y = bounds.get("max_y", math.inf)
        return (
            math.isfinite(x)
            and math.isfinite(y)
            and min_x <= x <= max_x
            and min_y <= y <= max_y
        )

    def resolve_zone_waypoints(self, zone_key: str) -> List[Tuple[float, float, float]]:
        zones = self.zones_data.get("zones", {})
        if zone_key in zones:
            return [
                (float(wp["x"]), float(wp["y"]), float(wp.get("yaw", 0.0)))
                for wp in zones[zone_key].get("waypoints", [])
            ]
        for z_info in zones.values():
            if zone_key in z_info.get("aliases", []):
                return [
                    (float(wp["x"]), float(wp["y"]), float(wp.get("yaw", 0.0)))
                    for wp in z_info.get("waypoints", [])
                ]
        return []

    def get_home_pose(self) -> Tuple[float, float, float]:
        home = self.zones_data.get("home", {})
        return (
            float(home.get("x", 0.0)),
            float(home.get("y", 0.0)),
            float(home.get("yaw", 0.0)),
        )

    # ------------------------------------------------------------------
    # Internal state & watchdog helpers
    # ------------------------------------------------------------------
    def _remember_event_id(self, event_id: str) -> bool:
        """Return True if event_id is new; False if already seen (idempotent)."""
        if not event_id:
            return True
        if event_id in self._seen_event_set:
            return False
        if len(self._seen_event_ids) == self._seen_event_ids.maxlen:
            oldest = self._seen_event_ids.popleft()
            self._seen_event_set.discard(oldest)
        self._seen_event_ids.append(event_id)
        self._seen_event_set.add(event_id)
        return True

    def _clear_interaction_context(self) -> None:
        self.active_target_id = None
        self.active_session_id = None
        self._interacting_deadline_mono = None
        self._pending_target = None

    def _is_l1_active(self) -> bool:
        return (
            self.min_lidar_dist_m is not None
            and math.isfinite(self.min_lidar_dist_m)
            and self.min_lidar_dist_m < self.cfg.l1_stop_dist_m
        )

    def _effective_safety_level(self) -> str:
        """Strictly enforce L0 > L1 > L2 > L3 > NONE at every state update."""
        if self.estop_locked or self.state == "ESTOP":
            return "L0"
        if self._is_l1_active():
            return "L1"
        return self._base_safety_level

    def _is_host_heartbeat_fresh(self, now_mono: float) -> bool:
        if self._last_host_hb_mono is None:
            return False
        return (now_mono - self._last_host_hb_mono) <= self.cfg.heartbeat_timeout_s

    def _is_scan_fresh(self, now_mono: float) -> bool:
        if self._last_scan_mono is None:
            return False
        return (now_mono - self._last_scan_mono) <= self.cfg.sensor_timeout_s

    def _is_odom_fresh(self, now_mono: float) -> bool:
        if self._last_odom_mono is None:
            return False
        return (now_mono - self._last_odom_mono) <= self.cfg.sensor_timeout_s

    def has_node_fault(self, now_mono: Optional[float] = None) -> bool:
        t = self._mono() if now_mono is None else now_mono
        return (
            not self._nav_action_available
            or not self._is_scan_fresh(t)
            or not self._is_odom_fresh(t)
        )

    def _is_lidar_safe_for_reset(self) -> bool:
        return (
            self.min_lidar_dist_m is not None
            and math.isfinite(self.min_lidar_dist_m)
            and self.min_lidar_dist_m >= self.cfg.l1_stop_dist_m
        )

    def can_reset_estop(self, now_mono: Optional[float] = None) -> bool:
        """Strict L0 reset readiness check per CONTRACT.md §5.2."""
        t = self._mono() if now_mono is None else now_mono
        return (
            self.estop_locked
            and self._is_host_heartbeat_fresh(t)
            and not self.has_node_fault(t)
            and self._is_lidar_safe_for_reset()
        )

    def _transition(self, new_state: str, safety_level: Optional[str] = None) -> bool:
        changed = False
        if new_state != self.state:
            self.prev_state = self.state
            self.state = new_state
            changed = True
        if safety_level is not None and safety_level not in ("L0", "L1"):
            self._base_safety_level = safety_level
        effective = self._effective_safety_level()
        if effective != self.safety_level:
            self.safety_level = effective
            changed = True
        return changed

    def _trigger_l0(self, reason: str, out: StepOutput) -> None:
        t0 = self._mono()
        already_locked = self.estop_locked and self.state == "ESTOP"
        self.estop_locked = True
        if not self.estop_reason or not already_locked:
            self.estop_reason = reason
        self._clear_interaction_context()
        self._resume_state = None
        self._nav_cmd_vel = Velocity2D(0.0, 0.0)
        self._base_safety_level = "NONE"
        if self._transition("ESTOP", "L0"):
            out.state_changed = True
        out.nav_commands.append(NavCommand(kind="cancel", reason=f"L0:{reason}"))
        if not already_locked:
            out.messages.append(
                OutgoingMessage(
                    topic="/hri/tts_text",
                    payload={
                        "schema_version": SCHEMA_VERSION,
                        "session_id": f"estop-{self._time_ms()}",
                        "target_role": "commander",
                        "text": f"已触发最高级急停锁定，原因：{reason}。请确认环境安全后在指挥界面手动复位。",
                        "priority": "estop",
                        "interrupt_current": True,
                        "cancel_only": False,
                        "ts_ms": self._time_ms(),
                    },
                )
            )
        self.last_estop_response_ms = (self._mono() - t0) * 1000.0

    # ------------------------------------------------------------------
    # Sensor & watchdog inputs
    # ------------------------------------------------------------------
    def on_scan(
        self,
        ranges: List[float],
        angle_min: float,
        angle_increment: float,
        range_min: float = 0.01,
        range_max: float = 30.0,
    ) -> StepOutput:
        out = StepOutput()
        self._last_scan_mono = self._mono()
        self.min_lidar_dist_m = compute_forward_min_lidar_dist(
            ranges=ranges,
            angle_min=angle_min,
            angle_increment=angle_increment,
            range_min=range_min,
            range_max=range_max,
            half_angle_deg=self.cfg.l1_forward_half_angle_deg,
        )
        effective = self._effective_safety_level()
        if effective != self.safety_level:
            self.safety_level = effective
            out.state_changed = True
        return out

    def on_odom(self, linear_x: float, angular_z: float) -> StepOutput:
        out = StepOutput()
        now_mono = self._mono()
        self._last_odom_mono = now_mono
        self._odom_vel = Velocity2D(float(linear_x), float(angular_z))

        is_zero = (
            abs(linear_x) <= self.cfg.stopped_linear_eps
            and abs(angular_z) <= self.cfg.stopped_angular_eps
        )
        prev_stopped = self.robot_stopped
        if is_zero:
            if self._stopped_since_mono is None:
                self._stopped_since_mono = now_mono
            self.robot_stopped = (now_mono - self._stopped_since_mono) >= self.cfg.stopped_hold_s
        else:
            self._stopped_since_mono = None
            self.robot_stopped = False

        if self.robot_stopped != prev_stopped:
            out.state_changed = True

        # Enter INTERACTING only when a pending victim target is waiting and not paused/estopped
        if (
            self.robot_stopped
            and self._pending_target is not None
            and not self.estop_locked
            and self.state not in ("PAUSED", "INTERACTING")
        ):
            self._enter_interacting(out)
        return out

    def on_nav_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        self._nav_cmd_vel = Velocity2D(float(linear_x), float(angular_z))

    def set_nav_action_available(self, available: bool, immediate: bool = False) -> StepOutput:
        """Track /navigate_to_pose availability with the same startup grace as /scan & /odom."""
        out = StepOutput()
        now_mono = self._mono()
        self._nav_action_available = bool(available)
        if self._nav_action_available:
            self._nav_ever_ready = True
            return out

        past_startup_grace = (now_mono - self._start_mono) > self.cfg.sensor_timeout_s
        if immediate or self._nav_ever_ready or past_startup_grace:
            self._trigger_l0("node_fault", out)
        return out

    def on_nav_goal_succeeded(self) -> StepOutput:
        """Called by ROS 2 node when active /navigate_to_pose succeeds."""
        out = StepOutput()
        if self.estop_locked or self.state in ("PAUSED", "INTERACTING"):
            return out
        if self.state in ("NAVIGATING", "EXPLORING"):
            if self._waypoint_queue:
                nxt = self._waypoint_queue.popleft()
                self._current_goal = nxt
                out.nav_commands.append(
                    NavCommand(kind="send_goal", x=nxt[0], y=nxt[1], yaw=nxt[2], reason="next_waypoint")
                )
            elif self._return_after_patrol:
                self._return_after_patrol = False
                home = self.get_home_pose()
                self._current_goal = home
                if self._transition("RETURNING", "L3"):
                    out.state_changed = True
                out.nav_commands.append(
                    NavCommand(kind="send_goal", x=home[0], y=home[1], yaw=home[2], reason="return_after_patrol")
                )
            else:
                self._current_goal = None
                self.active_task_id = None
                if self._transition("IDLE", "NONE"):
                    out.state_changed = True
        elif self.state == "RETURNING":
            self._current_goal = None
            self.active_task_id = None
            if self._transition("IDLE", "NONE"):
                out.state_changed = True
        return out

    def on_nav_goal_failed(self, reason: str = "nav_goal_failed") -> StepOutput:
        """Safely fall back to IDLE when active Nav2 goal is ABORTED or REJECTED."""
        out = StepOutput()
        if self.estop_locked or self.state not in MOTION_STATES:
            return out
        self._current_goal = None
        self._waypoint_queue.clear()
        self._return_after_patrol = False
        self.active_task_id = None
        self._resume_state = None
        out.rejected_reason = reason
        if self._transition("IDLE", "NONE"):
            out.state_changed = True
        return out

    def on_heartbeat(self, payload: dict) -> StepOutput:
        out = StepOutput()
        client_id = payload.get("client_id")
        if not isinstance(client_id, str):
            out.rejected_reason = "invalid_client_id"
            return out
        now_mono = self._mono()
        self._client_heartbeats[client_id] = now_mono
        if client_id == "host_bridge":
            self._last_host_hb_mono = now_mono
            ts_ms = payload.get("ts_ms")
            if isinstance(ts_ms, int):
                rtt = max(0.0, float(self._time_ms() - ts_ms))
                if rtt < 60000.0:
                    self._extra_metrics["bridge_rtt_ms"] = round(rtt, 2)
        return out

    def tick_watchdogs(self) -> StepOutput:
        """Periodic monotonic watchdog check (call at >= 5 Hz on STEADY_TIME)."""
        out = StepOutput()
        now_mono = self._mono()

        # 1. L0 heartbeat watchdog (host_bridge > 1000 ms after startup grace)
        hb_elapsed = (
            (now_mono - self._last_host_hb_mono)
            if self._last_host_hb_mono is not None
            else (now_mono - self._start_mono)
        )
        if hb_elapsed > self.cfg.heartbeat_timeout_s:
            self._trigger_l0("heartbeat_timeout", out)
            return out

        # 2. L0 critical node fault watchdog (/scan, /odom > 1000 ms, or Nav2 unavailable past startup grace)
        scan_elapsed = (
            (now_mono - self._last_scan_mono)
            if self._last_scan_mono is not None
            else (now_mono - self._start_mono)
        )
        odom_elapsed = (
            (now_mono - self._last_odom_mono)
            if self._last_odom_mono is not None
            else (now_mono - self._start_mono)
        )
        nav_fault = (not self._nav_action_available) and (
            self._nav_ever_ready or (now_mono - self._start_mono) > self.cfg.sensor_timeout_s
        )
        if (
            nav_fault
            or scan_elapsed > self.cfg.sensor_timeout_s
            or odom_elapsed > self.cfg.sensor_timeout_s
        ):
            self._trigger_l0("node_fault", out)
            return out

        # 3. INTERACTING monotonic protection timeout (timeout_ms + 5000 ms)
        if (
            self.state == "INTERACTING"
            and self._interacting_deadline_mono is not None
            and now_mono >= self._interacting_deadline_mono
        ):
            self._exit_interacting(out, reason="protection_timeout")

        return out

    # ------------------------------------------------------------------
    # Velocity arbitration (/cmd_vel_safe)
    # ------------------------------------------------------------------
    def compute_safe_cmd_vel(self) -> Velocity2D:
        """Single authoritative /cmd_vel_safe output enforcing L0 > L1 > L2 > L3."""
        # L0: ESTOP locked -> mandatory zero velocity
        if self.estop_locked or self.state == "ESTOP":
            return Velocity2D(0.0, 0.0)

        # Non-motion states -> mandatory zero velocity
        if self.state in ("IDLE", "PAUSED", "INTERACTING"):
            return Velocity2D(0.0, 0.0)

        # Pending victim target waiting to stop -> zero velocity
        if self._pending_target is not None:
            return Velocity2D(0.0, 0.0)

        vx = self._nav_cmd_vel.linear_x
        wz = self._nav_cmd_vel.angular_z

        # L1: forward obstacle < 0.25 m -> clamp positive linear.x to 0.0
        if self._is_l1_active() and vx > 0.0:
            vx = 0.0

        return Velocity2D(linear_x=vx, angular_z=wz)

    # ------------------------------------------------------------------
    # Multimodal HRI inputs
    # ------------------------------------------------------------------
    def on_gesture_event(self, payload: dict) -> StepOutput:
        out = StepOutput()
        event_id = str(payload.get("event_id", ""))
        if not self._remember_event_id(event_id):
            out.rejected_reason = "duplicate_event_id"
            return out
        if payload.get("fsm_state") != "ACTIVE":
            out.rejected_reason = "gesture_not_active"
            return out

        gesture = payload.get("gesture")
        if gesture == "Open_Palm":
            self._trigger_l0("gesture_open_palm", out)
            return out

        # L0 locked: ignore all non-GUI commands
        if self.estop_locked:
            out.rejected_reason = "estop_locked"
            return out

        if gesture == "Closed_Fist":
            self._handle_pause(out, level="L2")
        elif gesture == "Victory":
            self._handle_resume(out, level="L2")
        elif gesture == "Thumb_Down":
            self._handle_return_home(out, level="L2")
        elif gesture in ("Thumb_Up", "None"):
            pass
        else:
            out.rejected_reason = "unknown_gesture"
        return out

    def on_asr_text(self, payload: dict) -> StepOutput:
        """Handle /hri/asr_text: ONLY commander final emergency-stop shortcut."""
        out = StepOutput()
        if payload.get("source_role") != "commander":
            return out
        if payload.get("is_final") is not True:
            return out
        if payload.get("audio_status") != "ok":
            return out

        text = str(payload.get("text", "")).strip().lower()
        if any(kw in text for kw in ESTOP_VOICE_KEYWORDS):
            self._trigger_l0("voice_estop", out)
        return out

    def on_detection(self, payload: dict) -> StepOutput:
        """Handle /hazard/detections from M2 to trigger dual-object INTERACTING."""
        out = StepOutput()
        now_mono = self._mono()
        self._last_m2_det_mono = now_mono
        self._m2_det_stamps.append(now_mono)
        # L3 visual detection must NEVER preempt L0 ESTOP, L2 PAUSED, or an active INTERACTING session
        if self.estop_locked or self.state in ("PAUSED", "INTERACTING"):
            return out
        if self.active_target_id is not None or self._pending_target is not None:
            return out
        if payload.get("status") != "confirmed":
            return out
        victim_audio_id = payload.get("victim_audio_id")
        if not victim_audio_id:
            return out
        if payload.get("interaction_state") != "unvisited":
            return out

        target_id = str(payload.get("target_id", ""))
        if not target_id or target_id in self._visited_targets:
            return out

        map_xy = payload.get("map_xy")
        if not isinstance(map_xy, list) or len(map_xy) != 2:
            return out

        self._pending_target = PendingTarget(
            target_id=target_id,
            victim_audio_id=str(victim_audio_id),
            map_xy=(float(map_xy[0]), float(map_xy[1])),
        )
        if self.state in MOTION_STATES:
            self._resume_state = self.state
            out.nav_commands.append(NavCommand(kind="cancel", reason=f"stop_for_victim:{target_id}"))

        if self.robot_stopped:
            self._enter_interacting(out)
        return out

    def _enter_interacting(self, out: StepOutput) -> None:
        if self._pending_target is None or self.estop_locked or self.state in ("PAUSED", "INTERACTING"):
            return
        target = self._pending_target
        self._pending_target = None
        self._session_seq += 1
        session_id = f"vic-{target.target_id}-{self._session_seq:02d}"
        self.active_target_id = target.target_id
        self.active_session_id = session_id

        timeout_ms = self.cfg.victim_inquiry_timeout_ms
        self._interacting_deadline_mono = (
            self._mono() + (timeout_ms + self.cfg.victim_protection_extra_ms) / 1000.0
        )
        if self._transition("INTERACTING", "L3"):
            out.state_changed = True

        out.messages.append(
            OutgoingMessage(
                topic="/hri/victim_audio_req",
                payload={
                    "schema_version": SCHEMA_VERSION,
                    "session_id": session_id,
                    "target_id": target.target_id,
                    "inquiry_text": DEFAULT_INQUIRY_TEXT,
                    "timeout_ms": timeout_ms,
                    "ts_ms": self._time_ms(),
                },
            )
        )

    def _exit_interacting(self, out: StepOutput, reason: str) -> None:
        if self.active_target_id:
            self._visited_targets.add(self.active_target_id)
        self._clear_interaction_context()

        if self._resume_state in MOTION_STATES and self._current_goal:
            resume = self._resume_state
            self._resume_state = None
            goal = self._current_goal
            if self._transition(resume, "L3"):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(kind="send_goal", x=goal[0], y=goal[1], yaw=goal[2], reason=f"resume_after_interacting:{reason}")
            )
        elif self._waypoint_queue:
            self._resume_state = None
            nxt = self._waypoint_queue.popleft()
            self._current_goal = nxt
            if self._transition("NAVIGATING", "L3"):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(kind="send_goal", x=nxt[0], y=nxt[1], yaw=nxt[2], reason=f"resume_queue:{reason}")
            )
        else:
            self._resume_state = None
            if self._transition("IDLE", "NONE"):
                out.state_changed = True

    def on_task_cmd(self, payload: dict) -> StepOutput:
        """Handle /hri/task_cmd with strict validation, role isolation, and TTL check."""
        out = StepOutput()
        action = payload.get("action")
        source_role = payload.get("source_role")
        validated = payload.get("validated")
        ttl_ms = payload.get("ttl_ms")
        ts_ms = payload.get("ts_ms")
        params = payload.get("params") or {}

        # 1. TTL check (UTC Epoch ms)
        now_ms = self._time_ms()
        if not isinstance(ts_ms, int) or not isinstance(ttl_ms, int) or ttl_ms < 0:
            out.rejected_reason = "invalid_ttl"
            return out
        if (now_ms - ts_ms) > ttl_ms:
            out.rejected_reason = "expired_ttl"
            return out

        # 2. Victim record update (5-condition exit from INTERACTING)
        if action == "update_victim_record":
            if self.state != "INTERACTING":
                out.rejected_reason = "not_interacting"
                return out
            if source_role != "victim_sim" or validated is not True:
                out.rejected_reason = "invalid_victim_update"
                return out
            if (
                params.get("target_id") != self.active_target_id
                or payload.get("trace_id") != self.active_session_id
            ):
                out.rejected_reason = "session_or_target_mismatch"
                return out
            if params.get("interaction_state") not in ("responded", "no_response"):
                out.rejected_reason = "non_terminal_interaction_state"
                return out
            self._exit_interacting(out, reason=str(params["interaction_state"]))
            return out

        # 3. Non-motion query/reject actions do not move robot
        if action in ("query_status", "query_sop", "reject"):
            return out

        # 4. L0 ESTOP lock cannot be cleared by /hri/task_cmd
        if self.estop_locked:
            out.rejected_reason = "estop_locked"
            return out

        # 5. Runtime filter for commander motion commands
        if source_role != "commander":
            out.rejected_reason = "non_commander_motion_rejected"
            return out
        if validated is not True:
            out.rejected_reason = "unvalidated_task_rejected"
            return out

        task_id = str(payload.get("task_id", ""))
        if action == "pause":
            self._handle_pause(out, level="L2")
        elif action == "resume":
            self._handle_resume(out, level="L2")
        elif action == "return_home":
            self.active_task_id = task_id or self.active_task_id
            self._handle_return_home(out, level="L2")
        elif action == "navigate_to":
            goal = self._extract_goal_from_params(params)
            if goal is None:
                out.rejected_reason = "invalid_or_out_of_bounds_goal"
                return out
            self._clear_interaction_context()
            self._resume_state = None
            self.active_task_id = task_id or self.active_task_id
            self._waypoint_queue.clear()
            self._return_after_patrol = False
            self._current_goal = goal
            if self._transition("NAVIGATING", "L2"):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(kind="send_goal", x=goal[0], y=goal[1], yaw=goal[2], reason="task_navigate_to")
            )
        elif action == "start_patrol":
            waypoints = self._extract_patrol_waypoints(params)
            if not waypoints:
                out.rejected_reason = "empty_or_invalid_patrol_zones"
                return out
            self._clear_interaction_context()
            self._resume_state = None
            self.active_task_id = task_id or self.active_task_id
            self._waypoint_queue = deque(waypoints[1:])
            self._return_after_patrol = bool(params.get("return_after", False))
            self._current_goal = waypoints[0]
            if self._transition("EXPLORING", "L3"):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(
                    kind="send_goal",
                    x=waypoints[0][0],
                    y=waypoints[0][1],
                    yaw=waypoints[0][2],
                    reason="task_start_patrol",
                )
            )
        else:
            out.rejected_reason = f"unsupported_action:{action}"
        return out

    def on_gui_cmd(self, payload: dict) -> StepOutput:
        """Handle /hri/gui_cmd from Windows 4-panel GUI."""
        out = StepOutput()
        event_id = str(payload.get("event_id", ""))
        if not self._remember_event_id(event_id):
            out.rejected_reason = "duplicate_event_id"
            return out

        cmd = payload.get("cmd")
        params = payload.get("params") or {}
        operator_confirm = payload.get("operator_confirm")

        if cmd == "estop":
            self._trigger_l0("gui_estop", out)
            return out

        if cmd == "reset_estop":
            if not self.estop_locked:
                out.rejected_reason = "not_in_estop"
                return out
            if operator_confirm is not True:
                out.rejected_reason = "operator_confirm_required"
                return out
            if not self.can_reset_estop():
                out.rejected_reason = "reset_safety_conditions_not_met"
                return out
            self.estop_locked = False
            self.estop_reason = None
            self.active_task_id = None
            self._clear_interaction_context()
            self._resume_state = None
            self._current_goal = None
            self._waypoint_queue.clear()
            if self._transition("IDLE", "NONE"):
                out.state_changed = True
            return out

        if cmd == "confirm_target":
            return out

        # All remaining commands require ESTOP unlocked
        if self.estop_locked:
            out.rejected_reason = "estop_locked"
            return out

        if cmd == "pause":
            self._handle_pause(out, level="L2")
        elif cmd == "resume":
            self._handle_resume(out, level="L2")
        elif cmd == "return_home":
            self._handle_return_home(out, level="L2")
        elif cmd == "start_patrol":
            zones = params.get("zones") or list(self.zones_data.get("zones", {}).keys())
            waypoints = self._extract_patrol_waypoints({"zones": zones})
            if not waypoints:
                out.rejected_reason = "no_patrol_waypoints"
                return out
            self._clear_interaction_context()
            self._resume_state = None
            self.active_task_id = event_id or f"gui-patrol-{self._time_ms()}"
            self._waypoint_queue = deque(waypoints[1:])
            self._return_after_patrol = bool(params.get("return_after", True))
            self._current_goal = waypoints[0]
            if self._transition("EXPLORING", "L2"):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(
                    kind="send_goal",
                    x=waypoints[0][0],
                    y=waypoints[0][1],
                    yaw=waypoints[0][2],
                    reason="gui_start_patrol",
                )
            )
        elif cmd == "navigate_to":
            goal = self._extract_goal_from_params(params)
            if goal is None:
                out.rejected_reason = "invalid_or_out_of_bounds_goal"
                return out
            self._clear_interaction_context()
            self._resume_state = None
            self.active_task_id = event_id or f"gui-nav-{self._time_ms()}"
            self._waypoint_queue.clear()
            self._return_after_patrol = False
            self._current_goal = goal
            if self._transition("NAVIGATING", "L2"):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(kind="send_goal", x=goal[0], y=goal[1], yaw=goal[2], reason="gui_navigate_to")
            )
        else:
            out.rejected_reason = f"unknown_gui_cmd:{cmd}"
        return out

    # ------------------------------------------------------------------
    # Motion helpers
    # ------------------------------------------------------------------
    def _handle_pause(self, out: StepOutput, level: str) -> None:
        self._pending_target = None
        if self.state == "INTERACTING":
            self._clear_interaction_context()
            if self._transition("PAUSED", level):
                out.state_changed = True
        elif self.state in MOTION_STATES:
            self._resume_state = self.state
            if self._transition("PAUSED", level):
                out.state_changed = True
            out.nav_commands.append(NavCommand(kind="cancel", reason="pause"))
        elif self.state == "IDLE":
            self._resume_state = "IDLE"
            if self._transition("PAUSED", level):
                out.state_changed = True

    def _handle_resume(self, out: StepOutput, level: str) -> None:
        if self.state != "PAUSED":
            return
        target_state = self._resume_state or "IDLE"
        self._resume_state = None
        if target_state in MOTION_STATES and self._current_goal:
            goal = self._current_goal
            if self._transition(target_state, level):
                out.state_changed = True
            out.nav_commands.append(
                NavCommand(kind="send_goal", x=goal[0], y=goal[1], yaw=goal[2], reason="resume")
            )
        else:
            if self._transition("IDLE", "NONE"):
                out.state_changed = True

    def _handle_return_home(self, out: StepOutput, level: str) -> None:
        self._clear_interaction_context()
        self._resume_state = None
        home = self.get_home_pose()
        self._waypoint_queue.clear()
        self._return_after_patrol = False
        self._current_goal = home
        if self._transition("RETURNING", level):
            out.state_changed = True
        out.nav_commands.append(
            NavCommand(kind="send_goal", x=home[0], y=home[1], yaw=home[2], reason="return_home")
        )

    def _extract_goal_from_params(self, params: dict) -> Optional[Tuple[float, float, float]]:
        goal_xy = params.get("goal_xy")
        if isinstance(goal_xy, list) and len(goal_xy) in (2, 3):
            try:
                x = float(goal_xy[0])
                y = float(goal_xy[1])
                yaw = float(goal_xy[2]) if len(goal_xy) == 3 else 0.0
            except (TypeError, ValueError):
                return None
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(yaw)):
                return None
            if not self.is_in_bounds(x, y):
                return None
            return (x, y, yaw)
        zone_id = params.get("zone_id")
        if isinstance(zone_id, str) and zone_id:
            wps = self.resolve_zone_waypoints(zone_id)
            if wps and self.is_in_bounds(wps[0][0], wps[0][1]):
                return wps[0]
        return None

    def _extract_patrol_waypoints(self, params: dict) -> List[Tuple[float, float, float]]:
        result: List[Tuple[float, float, float]] = []
        zones = params.get("zones")
        if isinstance(zones, list):
            for z in zones:
                if isinstance(z, str):
                    for wp in self.resolve_zone_waypoints(z):
                        if self.is_in_bounds(wp[0], wp[1]):
                            result.append(wp)
        if not result and "goal_xy" in params:
            goal = self._extract_goal_from_params(params)
            if goal is not None:
                result.append(goal)
        return result

    # ------------------------------------------------------------------
    # State & metrics serialization (CONTRACT.md §4.9 & §4.10)
    # ------------------------------------------------------------------
    def update_extra_metrics(self, **kwargs: Optional[float]) -> None:
        for key, value in kwargs.items():
            if key in self._extra_metrics:
                self._extra_metrics[key] = value

    def build_state_payload(self) -> dict:
        now_mono = self._mono()
        return {
            "schema_version": SCHEMA_VERSION,
            "state": self.state,
            "prev_state": self.prev_state,
            "safety_level": self.safety_level,
            "estop_locked": self.estop_locked,
            "estop_reason": self.estop_reason,
            "can_reset_estop": self.can_reset_estop(now_mono),
            "min_lidar_dist_m": (
                round(self.min_lidar_dist_m, 3) if self.min_lidar_dist_m is not None else None
            ),
            "active_task_id": self.active_task_id,
            "active_target_id": self.active_target_id,
            "robot_stopped": self.robot_stopped,
            "ts_ms": self._time_ms(),
        }

    def build_metrics_payload(self) -> dict:
        now_mono = self._mono()
        while self._m2_det_stamps and (now_mono - self._m2_det_stamps[0]) > 5.0:
            self._m2_det_stamps.popleft()
        computed_m2_fps: Optional[float] = self._extra_metrics["m2_fps"]
        if computed_m2_fps is None and len(self._m2_det_stamps) >= 2:
            span = self._m2_det_stamps[-1] - self._m2_det_stamps[0]
            if span > 0.05:
                computed_m2_fps = round((len(self._m2_det_stamps) - 1) / span, 2)

        node_health = {
            "m1_sim_nav": not self.has_node_fault(now_mono),
            "m2_vision": (
                self._last_m2_det_mono is not None
                and (now_mono - self._last_m2_det_mono) <= 5.0
            ),
            "host_bridge": self._is_host_heartbeat_fresh(now_mono),
            "m3_gesture": (
                "m3_gesture" in self._client_heartbeats
                and (now_mono - self._client_heartbeats["m3_gesture"]) <= 3.0
            ),
            "m4_speech": (
                "m4_speech" in self._client_heartbeats
                and (now_mono - self._client_heartbeats["m4_speech"]) <= 3.0
            ),
            "m5_brain": (
                "m5_brain" in self._client_heartbeats
                and (now_mono - self._client_heartbeats["m5_brain"]) <= 3.0
            ),
            "m6_gui": (
                "m6_gui" in self._client_heartbeats
                and (now_mono - self._client_heartbeats["m6_gui"]) <= 3.0
            ),
        }
        return {
            "schema_version": SCHEMA_VERSION,
            "gazebo_rtf": self._extra_metrics["gazebo_rtf"],
            "bridge_rtt_ms": self._extra_metrics["bridge_rtt_ms"],
            "host_ram_pct": self._extra_metrics["host_ram_pct"],
            "host_cpu_pct": self._extra_metrics["host_cpu_pct"],
            "wsl_ram_mb": self._extra_metrics["wsl_ram_mb"],
            "m2_fps": computed_m2_fps,
            "m3_fps": self._extra_metrics["m3_fps"],
            "m3_p95_ms": self._extra_metrics["m3_p95_ms"],
            "m4_asr_rtf": self._extra_metrics["m4_asr_rtf"],
            "node_health": node_health,
            "ts_ms": self._time_ms(),
        }
