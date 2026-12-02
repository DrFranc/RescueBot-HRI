"""Local rosbridge WebSocket stub driving ArbitratorCore for Windows Stage 1 demo & tests."""

from __future__ import annotations

import asyncio
import base64
import json
import math
import sys
import threading
import time
from pathlib import Path
from typing import Optional, Set

from websockets.asyncio.server import ServerConnection, serve

REPO_ROOT = Path(__file__).resolve().parents[2]
ARB_PKG_ROOT = REPO_ROOT / "ros2_ws" / "src" / "m6_arbitrator"
for p in (str(REPO_ROOT), str(ARB_PKG_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from m6_arbitrator.arbitrator_core import (  # noqa: E402
    ArbitratorConfig,
    ArbitratorCore,
    SCHEMA_VERSION,
    compact_json,
)


def _make_synthetic_map() -> dict:
    w, h = 40, 34
    grid = [0] * (w * h)
    # Outer walls + a few ruins obstacles
    for x in range(w):
        grid[x] = 100
        grid[(h - 1) * w + x] = 100
    for y in range(h):
        grid[y * w] = 100
        grid[y * w + (w - 1)] = 100
    for y in range(10, 22):
        grid[y * w + 16] = 100
    for x in range(22, 32):
        grid[20 * w + x] = 100
    return {
        "info": {
            "width": w,
            "height": h,
            "resolution": 0.25,
            "origin": {"position": {"x": -5.0, "y": -4.25, "z": 0.0}},
        },
        "data": grid,
    }


def _make_synthetic_camera_frame(tick: int, state: str) -> dict:
    w, h = 160, 120
    buf = bytearray(w * h * 3)
    # Simple moving horizontal scanline + status color bar at top
    bar_color = (220, 45, 45) if state == "ESTOP" else (40, 160, 90)
    shift = (tick * 4) % w
    for y in range(h):
        for x in range(w):
            idx = (y * w + x) * 3
            if y < 14:
                buf[idx : idx + 3] = bytes(bar_color)
            elif abs(x - shift) < 4:
                buf[idx : idx + 3] = b"\x55\xb0\xff"
            else:
                v = 35 + ((x // 16 + y // 16) % 2) * 18
                buf[idx] = v
                buf[idx + 1] = v + 4
                buf[idx + 2] = v + 8
    return {
        "width": w,
        "height": h,
        "encoding": "rgb8",
        "data": base64.b64encode(bytes(buf)).decode("ascii"),
    }


class LocalRosbridgeStub:
    """In-process rosbridge_websocket emulator backed by the real M6 ArbitratorCore."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 9090,
        enable_synthetic_media: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.enable_synthetic_media = enable_synthetic_media
        self.core = ArbitratorCore(
            config=ArbitratorConfig(zones_path=REPO_ROOT / "interfaces" / "zones.json")
        )
        self._clients: Set[ServerConnection] = set()
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._robot_x = 0.0
        self._robot_y = 0.0
        self._tick = 0
        self.actual_port: int = port

    def start(self) -> None:
        self._stop_event.clear()
        self._ready_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="m6-stub-server", daemon=True)
        self._thread.start()
        self._ready_event.wait(timeout=5.0)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._serve_forever())
        finally:
            loop.close()

    async def _serve_forever(self) -> None:
        async with serve(self._handler, self.host, self.port, compression=None) as server:
            sockets = list(server.sockets or [])
            if sockets:
                self.actual_port = sockets[0].getsockname()[1]
            self._ready_event.set()
            sim_task = asyncio.create_task(self._sim_loop())
            try:
                while not self._stop_event.is_set():
                    await asyncio.sleep(0.1)
            finally:
                sim_task.cancel()

    async def _handler(self, ws: ServerConnection) -> None:
        self._clients.add(ws)
        try:
            if self.enable_synthetic_media:
                await ws.send(
                    json.dumps({"op": "publish", "topic": "/map", "msg": _make_synthetic_map()})
                )
            async for raw in ws:
                await self._on_packet(raw)
        except Exception:
            pass
        finally:
            self._clients.discard(ws)

    async def _on_packet(self, raw: str) -> None:
        try:
            pkt = json.loads(raw)
        except ValueError:
            return
        if pkt.get("op") != "publish":
            return
        topic = pkt.get("topic")
        msg = pkt.get("msg") or {}
        if not isinstance(topic, str) or "data" not in msg:
            return
        try:
            payload = json.loads(msg["data"])
        except (TypeError, ValueError):
            return

        if topic == "/system/heartbeat":
            out = self.core.on_heartbeat(payload)
        elif topic == "/hri/gui_cmd":
            out = self.core.on_gui_cmd(payload)
        elif topic == "/hri/gesture_event":
            out = self.core.on_gesture_event(payload)
        elif topic == "/hri/task_cmd":
            out = self.core.on_task_cmd(payload)
        elif topic == "/hri/asr_text":
            out = self.core.on_asr_text(payload)
        elif topic == "/hazard/detections":
            out = self.core.on_detection(payload)
        else:
            return

        for outgoing in out.messages:
            await self._broadcast_json(outgoing.topic, outgoing.payload)
        if out.state_changed:
            await self._broadcast_json("/system/state", self.core.build_state_payload())

    async def _sim_loop(self) -> None:
        ranges = [2.4] * 360
        ainc = (2.0 * math.pi) / 360.0
        while not self._stop_event.is_set():
            self._tick += 1
            self.core.on_scan(ranges, 0.0, ainc)
            vel = self.core.compute_safe_cmd_vel()
            if self.core.state in ("EXPLORING", "NAVIGATING", "RETURNING"):
                self.core.on_nav_cmd_vel(0.22, 0.15)
                vel = self.core.compute_safe_cmd_vel()
                self._robot_x = max(-4.5, min(4.5, self._robot_x + vel.linear_x * 0.2))
                self._robot_y = max(-3.8, min(3.8, self._robot_y + 0.04 * math.sin(self._tick * 0.2)))
            self.core.on_odom(vel.linear_x, vel.angular_z)
            self.core.set_nav_action_available(True)
            out = self.core.tick_watchdogs()
            for outgoing in out.messages:
                await self._broadcast_json(outgoing.topic, outgoing.payload)

            # 5 Hz /system/state
            await self._broadcast_json("/system/state", self.core.build_state_payload())

            if self.enable_synthetic_media:
                await self._broadcast_raw(
                    "/robot_pose",
                    {
                        "pose": {
                            "position": {"x": round(self._robot_x, 3), "y": round(self._robot_y, 3), "z": 0.0}
                        }
                    },
                )
                if self._tick % 2 == 0:
                    await self._broadcast_raw(
                        "/camera/image_raw",
                        _make_synthetic_camera_frame(self._tick, self.core.state),
                    )
                if self._tick == 15:
                    det = {
                        "schema_version": SCHEMA_VERSION,
                        "event_id": "det-demo-001",
                        "target_id": "V01",
                        "class_id": "victim_marker",
                        "status": "confirmed",
                        "review_reason": None,
                        "map_xy": [3.85, 0.8],
                        "score": 0.94,
                        "pose_cue": "fallen",
                        "evidence_path": "C:/rescuebot_assets/evidence/V01_demo.jpg",
                        "victim_audio_id": "V01",
                        "interaction_state": "unvisited",
                        "ts_ms": int(time.time() * 1000),
                    }
                    await self._broadcast_json("/hazard/detections", det)

            # 1 Hz /system/metrics
            if self._tick % 5 == 0:
                self.core.update_extra_metrics(
                    gazebo_rtf=0.92,
                    host_ram_pct=62.5,
                    host_cpu_pct=28.4,
                    wsl_ram_mb=1540.0,
                )
                await self._broadcast_json("/system/metrics", self.core.build_metrics_payload())

            await asyncio.sleep(0.2)

    async def _broadcast_json(self, topic: str, payload: dict) -> None:
        packet = json.dumps(
            {"op": "publish", "topic": topic, "msg": {"data": compact_json(payload)}},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        await self._broadcast_packet(packet)

    async def _broadcast_raw(self, topic: str, msg: dict) -> None:
        packet = json.dumps(
            {"op": "publish", "topic": topic, "msg": msg},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        await self._broadcast_packet(packet)

    async def _broadcast_packet(self, packet: str) -> None:
        dead = []
        for ws in list(self._clients):
            try:
                await ws.send(packet)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


if __name__ == "__main__":
    stub = LocalRosbridgeStub(host="127.0.0.1", port=9090, enable_synthetic_media=True)
    stub.start()
    print("LocalRosbridgeStub running on ws://127.0.0.1:9090 (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        stub.stop()
