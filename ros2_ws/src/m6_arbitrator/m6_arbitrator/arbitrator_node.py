"""ROS 2 Humble node wrapping ArbitratorCore for RescueBot-HRI (M6)."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Optional

import rclpy
from geometry_msgs.msg import PoseStamped, Twist
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from std_msgs.msg import String

from .arbitrator_core import (
    ArbitratorConfig,
    ArbitratorCore,
    NavCommand,
    NavGoalTracker,
    StepOutput,
    compact_json,
)


def _read_wsl_ram_mb() -> Optional[float]:
    """Read used memory in MiB from /proc/meminfo on WSL2/Linux."""
    meminfo = Path("/proc/meminfo")
    if not meminfo.is_file():
        return None
    try:
        vals = {}
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2:
                vals[parts[0].rstrip(":")] = int(parts[1])
        total_kb = vals.get("MemTotal")
        avail_kb = vals.get("MemAvailable")
        if total_kb is not None and avail_kb is not None:
            return round((total_kb - avail_kb) / 1024.0, 1)
    except (OSError, ValueError):
        return None
    return None


class M6ArbitratorNode(Node):
    """Central 7-state multimodal arbitrator and sole publisher of /cmd_vel_safe."""

    def __init__(self) -> None:
        super().__init__("m6_arbitrator")

        self.declare_parameter("zones_path", "")
        self.declare_parameter("l1_stop_dist_m", 0.25)
        self.declare_parameter("heartbeat_timeout_s", 1.0)
        self.declare_parameter("sensor_timeout_s", 1.0)
        self.declare_parameter("cmd_vel_hz", 25.0)

        zones_param = self.get_parameter("zones_path").get_parameter_value().string_value
        cfg = ArbitratorConfig(
            l1_stop_dist_m=float(self.get_parameter("l1_stop_dist_m").value),
            heartbeat_timeout_s=float(self.get_parameter("heartbeat_timeout_s").value),
            sensor_timeout_s=float(self.get_parameter("sensor_timeout_s").value),
            zones_path=Path(zones_param) if zones_param else None,
        )
        self.core = ArbitratorCore(config=cfg)
        self._goal_tracker = NavGoalTracker()

        # STEADY_TIME clock for safety watchdogs, /cmd_vel_safe, and metrics (CONTRACT.md §2.3)
        self._steady_clock = Clock(clock_type=ClockType.STEADY_TIME)
        self._prev_sim_ns: Optional[int] = None
        self._prev_rtf_mono: Optional[float] = None

        reliable_qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)

        # Sole publisher of /cmd_vel_safe (20-50 Hz)
        self._cmd_vel_pub = self.create_publisher(Twist, "/cmd_vel_safe", reliable_qos)
        self._state_pub = self.create_publisher(String, "/system/state", reliable_qos)
        self._metrics_pub = self.create_publisher(String, "/system/metrics", reliable_qos)
        self._victim_req_pub = self.create_publisher(String, "/hri/victim_audio_req", reliable_qos)
        self._tts_pub = self.create_publisher(String, "/hri/tts_text", reliable_qos)

        # Standard ROS 2 subscriptions
        self.create_subscription(LaserScan, "/scan", self._on_scan, qos_profile_sensor_data)
        self.create_subscription(Odometry, "/odom", self._on_odom, qos_profile_sensor_data)
        self.create_subscription(Twist, "/cmd_vel_nav", self._on_cmd_vel_nav, reliable_qos)

        # Custom JSON business subscriptions (std_msgs/msg/String)
        self.create_subscription(String, "/hazard/detections", self._on_detection, reliable_qos)
        self.create_subscription(String, "/hri/gesture_event", self._on_gesture, reliable_qos)
        self.create_subscription(String, "/hri/asr_text", self._on_asr, reliable_qos)
        self.create_subscription(String, "/hri/task_cmd", self._on_task_cmd, reliable_qos)
        self.create_subscription(String, "/hri/gui_cmd", self._on_gui_cmd, reliable_qos)
        self.create_subscription(String, "/system/heartbeat", self._on_heartbeat, reliable_qos)

        # Nav2 /navigate_to_pose Action Client
        self._nav_client = ActionClient(self, NavigateToPose, "/navigate_to_pose")

        # Periodic timers explicitly bound to STEADY_TIME (immune to Gazebo /clock pause)
        cmd_vel_hz = max(20.0, min(50.0, float(self.get_parameter("cmd_vel_hz").value)))
        self.create_timer(1.0 / cmd_vel_hz, self._publish_safe_cmd_vel, clock=self._steady_clock)
        self.create_timer(0.2, self._on_state_and_watchdog_timer, clock=self._steady_clock)  # 5 Hz
        self.create_timer(1.0, self._on_metrics_timer, clock=self._steady_clock)  # 1 Hz

        self.get_logger().info(
            "m6_arbitrator started (STEADY_TIME watchdogs, 7-state FSM + L0-L3 interlock, sole /cmd_vel_safe publisher)"
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _parse_json(self, msg: String, topic: str) -> Optional[dict]:
        try:
            data = json.loads(msg.data)
            if isinstance(data, dict):
                return data
        except ValueError as exc:
            self.get_logger().warning(f"Invalid JSON on {topic}: {exc}")
        return None

    def _cancel_handle(self, handle) -> None:
        if handle is None:
            return
        try:
            handle.cancel_goal_async()
        except Exception as exc:  # pragma: no cover
            self.get_logger().warning(f"Failed to cancel Nav2 goal: {exc}")

    def _apply_step(self, out: StepOutput) -> None:
        for nav_cmd in out.nav_commands:
            self._execute_nav_command(nav_cmd)
        for outgoing in out.messages:
            ros_msg = String()
            ros_msg.data = compact_json(outgoing.payload)
            if outgoing.topic == "/hri/victim_audio_req":
                self._victim_req_pub.publish(ros_msg)
            elif outgoing.topic == "/hri/tts_text":
                self._tts_pub.publish(ros_msg)
        if out.state_changed:
            self._publish_state()
            self._publish_safe_cmd_vel()

    def _execute_nav_command(self, cmd: NavCommand) -> None:
        if cmd.kind == "cancel":
            handle = self._goal_tracker.begin_cancel()
            self._cancel_handle(handle)
            return

        if cmd.kind == "send_goal":
            if not self._nav_client.server_is_ready():
                out = self.core.set_nav_action_available(False, immediate=True)
                self._apply_step(out)
                return

            prev_handle, goal_seq = self._goal_tracker.begin_send_goal()
            self._cancel_handle(prev_handle)

            goal_msg = NavigateToPose.Goal()
            pose = PoseStamped()
            pose.header.frame_id = self.core.zones_data.get("map_frame", "map")
            # Keep NavigateToPose stamp on ROS sim clock (/clock)
            pose.header.stamp = self.get_clock().now().to_msg()
            pose.pose.position.x = float(cmd.x)
            pose.pose.position.y = float(cmd.y)
            pose.pose.orientation.z = math.sin(float(cmd.yaw) / 2.0)
            pose.pose.orientation.w = math.cos(float(cmd.yaw) / 2.0)
            goal_msg.pose = pose

            send_future = self._nav_client.send_goal_async(goal_msg)
            send_future.add_done_callback(
                lambda fut, seq=goal_seq: self._on_goal_response(fut, seq)
            )

    def _on_goal_response(self, future, seq: int) -> None:
        try:
            goal_handle = future.result()
        except Exception as exc:  # pragma: no cover
            self.get_logger().error(f"Nav2 send_goal exception: {exc}")
            goal_handle = None

        accepted = bool(goal_handle is not None and goal_handle.accepted)
        decision = self._goal_tracker.on_goal_response(
            seq=seq,
            goal_handle=goal_handle,
            accepted=accepted,
            estop_locked=self.core.estop_locked,
            state=self.core.state,
        )
        if decision == "cancel_stale_or_unsafe":
            self.get_logger().info(f"Canceling stale/unsafe Nav2 goal seq={seq}")
            self._cancel_handle(goal_handle)
            return
        if decision == "rejected":
            self.get_logger().warning(f"Nav2 goal seq={seq} rejected; falling back to IDLE")
            self._apply_step(self.core.on_nav_goal_failed("nav2_goal_rejected"))
            return
        if decision == "accepted":
            result_future = goal_handle.get_result_async()
            result_future.add_done_callback(
                lambda fut, s=seq: self._on_goal_result(fut, s)
            )

    def _on_goal_result(self, future, seq: int) -> None:
        try:
            result = future.result()
            status = getattr(result, "status", None)
        except Exception as exc:  # pragma: no cover
            self.get_logger().warning(f"Nav2 result exception: {exc}")
            status = None

        outcome = self._goal_tracker.on_goal_result(seq=seq, status=status)
        if outcome == "ignored_stale" or outcome == "canceled":
            return
        if outcome == "succeeded":
            self._apply_step(self.core.on_nav_goal_succeeded())
        elif outcome == "failed":
            self.get_logger().warning(f"Nav2 goal seq={seq} ended with status={status}; falling back to IDLE")
            self._apply_step(self.core.on_nav_goal_failed(f"nav2_status_{status}"))

    def _publish_state(self) -> None:
        msg = String()
        msg.data = compact_json(self.core.build_state_payload())
        self._state_pub.publish(msg)

    def _publish_safe_cmd_vel(self) -> None:
        vel = self.core.compute_safe_cmd_vel()
        twist = Twist()
        twist.linear.x = float(vel.linear_x)
        twist.angular.z = float(vel.angular_z)
        self._cmd_vel_pub.publish(twist)

    def _sample_gazebo_rtf(self) -> Optional[float]:
        """Compute Gazebo RTF from /clock delta divided by monotonic wall-time delta."""
        sim_ns = self.get_clock().now().nanoseconds
        now_mono = time.monotonic()
        rtf: Optional[float] = None
        if self._prev_sim_ns is not None and self._prev_rtf_mono is not None:
            dt_mono = now_mono - self._prev_rtf_mono
            if dt_mono > 0.1 and sim_ns > 0 and self._prev_sim_ns > 0:
                dt_sim = (sim_ns - self._prev_sim_ns) / 1e9
                if dt_sim >= 0.0:
                    rtf = round(dt_sim / dt_mono, 3)
        self._prev_sim_ns = sim_ns
        self._prev_rtf_mono = now_mono
        return rtf

    # ------------------------------------------------------------------
    # ROS 2 callbacks
    # ------------------------------------------------------------------
    def _on_scan(self, msg: LaserScan) -> None:
        out = self.core.on_scan(
            ranges=list(msg.ranges),
            angle_min=float(msg.angle_min),
            angle_increment=float(msg.angle_increment),
            range_min=float(msg.range_min),
            range_max=float(msg.range_max),
        )
        self._apply_step(out)

    def _on_odom(self, msg: Odometry) -> None:
        out = self.core.on_odom(
            linear_x=float(msg.twist.twist.linear.x),
            angular_z=float(msg.twist.twist.angular.z),
        )
        self._apply_step(out)

    def _on_cmd_vel_nav(self, msg: Twist) -> None:
        self.core.on_nav_cmd_vel(
            linear_x=float(msg.linear.x),
            angular_z=float(msg.angular.z),
        )

    def _on_detection(self, msg: String) -> None:
        payload = self._parse_json(msg, "/hazard/detections")
        if payload is not None:
            self._apply_step(self.core.on_detection(payload))

    def _on_gesture(self, msg: String) -> None:
        payload = self._parse_json(msg, "/hri/gesture_event")
        if payload is not None:
            self._apply_step(self.core.on_gesture_event(payload))

    def _on_asr(self, msg: String) -> None:
        payload = self._parse_json(msg, "/hri/asr_text")
        if payload is not None:
            self._apply_step(self.core.on_asr_text(payload))

    def _on_task_cmd(self, msg: String) -> None:
        payload = self._parse_json(msg, "/hri/task_cmd")
        if payload is not None:
            self._apply_step(self.core.on_task_cmd(payload))

    def _on_gui_cmd(self, msg: String) -> None:
        payload = self._parse_json(msg, "/hri/gui_cmd")
        if payload is not None:
            self._apply_step(self.core.on_gui_cmd(payload))

    def _on_heartbeat(self, msg: String) -> None:
        payload = self._parse_json(msg, "/system/heartbeat")
        if payload is not None:
            self._apply_step(self.core.on_heartbeat(payload))

    def _on_state_and_watchdog_timer(self) -> None:
        # Apply StepOutput from both availability check and watchdog tick (never drop StepOutput)
        self._apply_step(self.core.set_nav_action_available(self._nav_client.server_is_ready()))
        self._apply_step(self.core.tick_watchdogs())
        self._publish_state()

    def _on_metrics_timer(self) -> None:
        self.core.update_extra_metrics(
            gazebo_rtf=self._sample_gazebo_rtf(),
            wsl_ram_mb=_read_wsl_ram_mb(),
        )
        msg = String()
        msg.data = compact_json(self.core.build_metrics_payload())
        self._metrics_pub.publish(msg)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = M6ArbitratorNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
