"""Windows-side rosbridge WebSocket client, 5 Hz host_bridge heartbeat daemon, and ledger."""

from __future__ import annotations

import asyncio
import csv
import json
import os
import queue
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from websockets.asyncio.client import connect

SCHEMA_VERSION = "1.0"
DEFAULT_ROSBRIDGE_URL = "ws://127.0.0.1:9090"

VALID_GUI_CMDS = (
    "estop",
    "reset_estop",
    "pause",
    "resume",
    "return_home",
    "start_patrol",
    "confirm_target",
    "navigate_to",
)


def compact_json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


_WSL_MNT_RE = re.compile(r"^/mnt/([a-zA-Z])/(.*)$")


def resolve_evidence_path(raw_path: str, assets_dir: Optional[Path] = None) -> Optional[Path]:
    """Resolve M2 evidence_path across WSL2 (/mnt/c/...) and Windows (C:/...) formats."""
    text = (raw_path or "").strip()
    if not text:
        return None
    m = _WSL_MNT_RE.match(text.replace("\\", "/"))
    if m:
        drive = m.group(1).upper()
        rest = m.group(2)
        return Path(f"{drive}:/{rest}")
    p = Path(text)
    if p.is_absolute():
        return p
    base = assets_dir or Path(os.getenv("RESCUEBOT_ASSETS_DIR", r"C:\rescuebot_assets"))
    return base / p


class MetricsLogger:
    """Append /system/metrics samples to JSONL and/or CSV for W15 analysis."""

    CSV_FIELDS = (
        "ts_ms",
        "gazebo_rtf",
        "bridge_rtt_ms",
        "host_ram_pct",
        "host_cpu_pct",
        "wsl_ram_mb",
        "m2_fps",
        "m3_fps",
        "m3_p95_ms",
        "m4_asr_rtf",
        "healthy_nodes",
        "total_nodes",
    )

    def __init__(
        self,
        jsonl_path: Optional[Path] = None,
        csv_path: Optional[Path] = None,
    ) -> None:
        self.jsonl_path = jsonl_path
        self.csv_path = csv_path
        if self.jsonl_path is not None and self.csv_path is None:
            self.csv_path = self.jsonl_path.with_suffix(".csv")

    def write(self, payload: dict) -> None:
        if self.jsonl_path is not None:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(compact_json(payload) + "\n")
        if self.csv_path is not None:
            self.csv_path.parent.mkdir(parents=True, exist_ok=True)
            need_header = not self.csv_path.exists() or self.csv_path.stat().st_size == 0
            health = payload.get("node_health") or {}
            row = {
                "ts_ms": payload.get("ts_ms"),
                "gazebo_rtf": payload.get("gazebo_rtf"),
                "bridge_rtt_ms": payload.get("bridge_rtt_ms"),
                "host_ram_pct": payload.get("host_ram_pct"),
                "host_cpu_pct": payload.get("host_cpu_pct"),
                "wsl_ram_mb": payload.get("wsl_ram_mb"),
                "m2_fps": payload.get("m2_fps"),
                "m3_fps": payload.get("m3_fps"),
                "m3_p95_ms": payload.get("m3_p95_ms"),
                "m4_asr_rtf": payload.get("m4_asr_rtf"),
                "healthy_nodes": sum(1 for v in health.values() if v),
                "total_nodes": len(health),
            }
            with self.csv_path.open("a", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=self.CSV_FIELDS)
                if need_header:
                    writer.writeheader()
                writer.writerow(row)


def build_heartbeat_payload(
    seq: int,
    client_id: str = "host_bridge",
    ts_ms: Optional[int] = None,
) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "client_id": client_id,
        "seq": int(seq),
        "ts_ms": int(time.time() * 1000) if ts_ms is None else int(ts_ms),
    }


def build_gui_cmd(
    cmd: str,
    params: Optional[dict] = None,
    operator_confirm: bool = False,
    event_id: Optional[str] = None,
    ts_ms: Optional[int] = None,
) -> dict:
    """Build a contract-compliant /hri/gui_cmd payload with hard safety checks."""
    if cmd not in VALID_GUI_CMDS:
        raise ValueError(f"Unsupported gui_cmd: {cmd}")
    clean_params = dict(params or {})
    if cmd == "reset_estop" and operator_confirm is not True:
        raise ValueError("reset_estop requires operator_confirm=True")
    if cmd == "confirm_target":
        target_id = clean_params.get("target_id")
        human_verified = clean_params.get("human_verified")
        if not isinstance(target_id, str) or not target_id:
            raise ValueError("confirm_target requires non-empty string params.target_id")
        if type(human_verified) is not bool:
            raise ValueError("confirm_target requires boolean params.human_verified")

    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id or f"gui-{uuid.uuid4().hex[:8]}",
        "cmd": cmd,
        "params": clean_params,
        "operator_confirm": bool(operator_confirm),
        "ts_ms": int(time.time() * 1000) if ts_ms is None else int(ts_ms),
    }


@dataclass
class LedgerEntry:
    target_id: str
    class_id: str = "unknown"
    status: str = "needs_review"
    review_reason: Optional[str] = None
    map_xy: Optional[List[float]] = None
    score: float = 0.0
    pose_cue: str = "unknown"
    evidence_path: str = ""
    victim_audio_id: Optional[str] = None
    interaction_state: str = "unvisited"
    clues: List[str] = field(default_factory=list)
    human_verified: Optional[bool] = None
    ts_ms: int = 0


class DisasterLedger:
    """Tracks /hazard/detections and validated update_victim_record updates."""

    def __init__(self) -> None:
        self.entries: Dict[str, LedgerEntry] = {}

    def apply_detection(self, payload: dict) -> Optional[LedgerEntry]:
        target_id = payload.get("target_id")
        if not isinstance(target_id, str) or not target_id:
            return None
        existing = self.entries.get(target_id)
        entry = existing or LedgerEntry(target_id=target_id)
        entry.class_id = str(payload.get("class_id", entry.class_id))
        incoming_status = str(payload.get("status", entry.status))
        map_xy = payload.get("map_xy")
        incoming_xy = list(map_xy) if isinstance(map_xy, list) and len(map_xy) == 2 else None

        # Preserve confirmed coordinates against transient needs_review(map_xy=null) glitches
        keep_confirmed = (
            existing is not None
            and existing.status == "confirmed"
            and existing.map_xy is not None
            and incoming_status == "needs_review"
            and incoming_xy is None
        )
        if not keep_confirmed:
            entry.status = incoming_status
            entry.review_reason = payload.get("review_reason")
            entry.map_xy = incoming_xy

        entry.score = float(payload.get("score", entry.score))
        entry.pose_cue = str(payload.get("pose_cue", entry.pose_cue))
        entry.evidence_path = str(payload.get("evidence_path", entry.evidence_path))
        entry.victim_audio_id = payload.get("victim_audio_id")
        # Preserve terminal interaction_state if already updated by validated victim record
        incoming_state = str(payload.get("interaction_state", entry.interaction_state))
        if entry.interaction_state not in ("responded", "no_response"):
            entry.interaction_state = incoming_state
        entry.ts_ms = int(payload.get("ts_ms", entry.ts_ms))
        self.entries[target_id] = entry
        return entry

    def apply_task_cmd(self, payload: dict) -> Optional[LedgerEntry]:
        """Update clues and interaction_state ONLY for validated update_victim_record."""
        if payload.get("action") != "update_victim_record":
            return None
        if payload.get("validated") is not True:
            return None
        if payload.get("source_role") != "victim_sim":
            return None
        params = payload.get("params") or {}
        target_id = params.get("target_id")
        clues = params.get("clues")
        interaction_state = params.get("interaction_state")
        if not isinstance(target_id, str) or not target_id:
            return None
        if interaction_state not in ("responded", "no_response"):
            return None
        if not isinstance(clues, list) or not all(isinstance(c, str) for c in clues):
            return None

        entry = self.entries.get(target_id) or LedgerEntry(target_id=target_id)
        entry.clues = list(clues)
        entry.interaction_state = interaction_state
        entry.ts_ms = int(payload.get("ts_ms", entry.ts_ms))
        self.entries[target_id] = entry
        return entry

    def mark_human_verified(self, target_id: str, verified: bool) -> Optional[LedgerEntry]:
        entry = self.entries.get(target_id)
        if entry is None:
            return None
        entry.human_verified = bool(verified)
        return entry


class RosbridgeClient:
    """Background asyncio rosbridge client with 5 Hz host_bridge heartbeat."""

    SUBSCRIPTIONS = (
        ("/system/state", "std_msgs/msg/String", 0),
        ("/system/metrics", "std_msgs/msg/String", 0),
        ("/hazard/detections", "std_msgs/msg/String", 0),
        ("/hri/asr_text", "std_msgs/msg/String", 0),
        ("/hri/task_cmd", "std_msgs/msg/String", 0),
        ("/hri/victim_audio_req", "std_msgs/msg/String", 0),
        ("/robot_pose", "geometry_msgs/msg/PoseStamped", 100),
        ("/map", "nav_msgs/msg/OccupancyGrid", 1000),
        ("/camera/image_raw", "sensor_msgs/msg/Image", 100),
    )

    def __init__(
        self,
        url: str = DEFAULT_ROSBRIDGE_URL,
        heartbeat_hz: float = 5.0,
    ) -> None:
        self.url = url
        self.heartbeat_interval_s = 1.0 / max(1.0, float(heartbeat_hz))
        self.incoming: queue.Queue[tuple[str, object]] = queue.Queue(maxsize=256)
        self.connected: bool = False
        self.heartbeat_enabled: bool = True
        self._hb_seq: int = 0

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._outbound: Optional[asyncio.Queue[str]] = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="m6-rosbridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._loop is not None:
            self._loop.call_soon_threadsafe(lambda: None)
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def send_gui_cmd(
        self,
        cmd: str,
        params: Optional[dict] = None,
        operator_confirm: bool = False,
    ) -> dict:
        payload = build_gui_cmd(cmd=cmd, params=params, operator_confirm=operator_confirm)
        self.publish_json("/hri/gui_cmd", payload)
        return payload

    def publish_json(self, topic: str, payload: dict) -> None:
        packet = json.dumps(
            {
                "op": "publish",
                "topic": topic,
                "type": "std_msgs/msg/String",
                "msg": {"data": compact_json(payload)},
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        if self._loop is not None and self._outbound is not None:
            self._loop.call_soon_threadsafe(self._outbound.put_nowait, packet)

    def set_heartbeat_enabled(self, enabled: bool) -> None:
        self.heartbeat_enabled = bool(enabled)

    # ------------------------------------------------------------------
    # Asyncio worker thread
    # ------------------------------------------------------------------
    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._outbound = asyncio.Queue()
        try:
            loop.run_until_complete(self._connection_supervisor())
        finally:
            loop.close()

    async def _connection_supervisor(self) -> None:
        while not self._stop_event.is_set():
            try:
                # Mandatory proxy=None, compression=None per CONTRACT.md §2.1 & §7;
                # raise max_size to 16 MiB so 640x480 RGB8 Base64 /camera/image_raw (~1.23 MB) does not trigger 1009
                async with connect(
                    self.url,
                    open_timeout=5,
                    proxy=None,
                    compression=None,
                    max_size=16 * 1024 * 1024,
                ) as ws:
                    self.connected = True
                    self._enqueue(("__connection__", True))
                    await self._setup_topics(ws)

                    sender_task = asyncio.create_task(self._sender_loop(ws))
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws))
                    receiver_task = asyncio.create_task(self._receiver_loop(ws))
                    done, pending = await asyncio.wait(
                        {sender_task, hb_task, receiver_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    for task in done:
                        task.exception() if not task.cancelled() else None
            except Exception as exc:
                self._enqueue(("__error__", str(exc)))
            finally:
                if self.connected:
                    self.connected = False
                    self._enqueue(("__connection__", False))
            if not self._stop_event.is_set():
                await asyncio.sleep(0.5)

    async def _setup_topics(self, ws) -> None:
        for topic in ("/hri/gui_cmd", "/system/heartbeat"):
            await ws.send(
                json.dumps({"op": "advertise", "topic": topic, "type": "std_msgs/msg/String"})
            )
        for topic, msg_type, throttle_ms in self.SUBSCRIPTIONS:
            sub = {"op": "subscribe", "topic": topic, "type": msg_type}
            if throttle_ms > 0:
                sub["throttle_rate"] = throttle_ms
            await ws.send(json.dumps(sub))

    async def _heartbeat_loop(self, ws) -> None:
        while not self._stop_event.is_set():
            if self.heartbeat_enabled:
                self._hb_seq += 1
                payload = build_heartbeat_payload(seq=self._hb_seq, client_id="host_bridge")
                await ws.send(
                    json.dumps(
                        {
                            "op": "publish",
                            "topic": "/system/heartbeat",
                            "type": "std_msgs/msg/String",
                            "msg": {"data": compact_json(payload)},
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                    )
                )
            await asyncio.sleep(self.heartbeat_interval_s)

    async def _sender_loop(self, ws) -> None:
        assert self._outbound is not None
        while not self._stop_event.is_set():
            try:
                packet = await asyncio.wait_for(self._outbound.get(), timeout=0.2)
            except asyncio.TimeoutError:
                continue
            await ws.send(packet)

    async def _receiver_loop(self, ws) -> None:
        while not self._stop_event.is_set():
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=0.25)
            except asyncio.TimeoutError:
                continue
            try:
                packet = json.loads(raw)
            except ValueError:
                continue
            if packet.get("op") != "publish":
                continue
            topic = packet.get("topic")
            msg = packet.get("msg")
            if not isinstance(topic, str) or not isinstance(msg, dict):
                continue
            if "data" in msg and isinstance(msg["data"], str) and topic.startswith(
                ("/system/", "/hazard/", "/hri/")
            ):
                try:
                    parsed = json.loads(msg["data"])
                except ValueError:
                    continue
                self._enqueue((topic, parsed))
            else:
                self._enqueue((topic, msg))

    def _enqueue(self, item: tuple[str, object]) -> None:
        try:
            self.incoming.put_nowait(item)
        except queue.Full:
            try:
                self.incoming.get_nowait()
            except queue.Empty:
                pass
            try:
                self.incoming.put_nowait(item)
            except queue.Full:
                pass
