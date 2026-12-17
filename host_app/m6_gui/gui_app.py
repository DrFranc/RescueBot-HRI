"""RescueBot-HRI M6 4-Panel Commander GUI (Windows host_app/m6_gui)."""

from __future__ import annotations

import argparse
import base64
import json
import queue
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageTk

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

from bridge_client import (  # noqa: E402
    DEFAULT_ROSBRIDGE_URL,
    DisasterLedger,
    MetricsLogger,
    RosbridgeClient,
    resolve_evidence_path,
)
from host_monitor import HostResourceMonitor  # noqa: E402

REPO_ROOT = THIS_DIR.parents[1]


def _load_zone_ids() -> List[str]:
    zones_file = REPO_ROOT / "interfaces" / "zones.json"
    try:
        data = json.loads(zones_file.read_text(encoding="utf-8"))
        zones = list((data.get("zones") or {}).keys())
        if zones:
            return zones
    except (OSError, ValueError):
        pass
    return ["zone_A", "zone_B", "zone_C"]


STATE_COLORS = {
    "IDLE": "#3b82f6",
    "EXPLORING": "#10b981",
    "NAVIGATING": "#06b6d4",
    "INTERACTING": "#f59e0b",
    "PAUSED": "#8b5cf6",
    "RETURNING": "#6366f1",
    "ESTOP": "#dc2626",
}


class RescueBotCommanderGUI:
    """4-panel commander GUI aligned with host_app/m6_gui/README.md."""

    def __init__(
        self,
        root: tk.Tk,
        client: RosbridgeClient,
        metrics_log_path: Optional[Path] = None,
        metrics_csv_path: Optional[Path] = None,
    ) -> None:
        self.root = root
        self.client = client
        self.metrics_logger = MetricsLogger(jsonl_path=metrics_log_path, csv_path=metrics_csv_path)
        self.ledger = DisasterLedger()
        self.host_monitor = HostResourceMonitor()
        self.host_monitor.sample()  # prime CPU delta baseline
        self._zone_ids = _load_zone_ids()
        self._evidence_preview_photo: Optional[ImageTk.PhotoImage] = None

        self.root.title("RescueBot-HRI · M6 四宫格指挥控制台")
        self.root.geometry("1280x820")
        self.root.minsize(1024, 680)

        self._latest_state: dict = {
            "state": "IDLE",
            "safety_level": "NONE",
            "estop_locked": False,
            "estop_reason": None,
            "can_reset_estop": False,
            "min_lidar_dist_m": None,
            "robot_stopped": False,
        }
        self._last_logged_state: Optional[str] = None
        self._map_info: Optional[dict] = None
        self._map_photo: Optional[ImageTk.PhotoImage] = None
        self._cam_photo: Optional[ImageTk.PhotoImage] = None
        self._last_cam_render_mono: float = 0.0
        self._trail: List[Tuple[float, float]] = []
        self._marker_canvas_ids: Dict[int, str] = {}

        self._build_layout()
        self.client.start()
        self.root.after(50, self._poll_incoming)

    # ------------------------------------------------------------------
    # UI Construction (4 Panels)
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # Top-Left: Real-time Disaster Map
        tl = ttk.LabelFrame(self.root, text="左上 · 实时灾情地图主区 (/map, /robot_pose, /hazard/detections)")
        tl.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        tl.rowconfigure(0, weight=1)
        tl.columnconfigure(0, weight=1)
        self.map_canvas = tk.Canvas(tl, bg="#111827", highlightthickness=0)
        self.map_canvas.grid(row=0, column=0, sticky="nsew")
        self.map_canvas.bind("<Button-1>", self._on_map_click)
        self.map_detail_var = tk.StringVar(value="点击地图上的语义标记查看详情（坐标 / 置信度 / 证据 / 交互状态）")
        ttk.Label(tl, textvariable=self.map_detail_var).grid(row=1, column=0, sticky="ew", padx=4, pady=2)

        # Top-Right: Robot Camera View + State Badge
        tr = ttk.LabelFrame(self.root, text="右上 · 实时机器人视角 (/camera/image_raw) 与系统状态")
        tr.grid(row=0, column=1, sticky="nsew", padx=6, pady=6)
        tr.rowconfigure(1, weight=1)
        tr.columnconfigure(0, weight=1)

        badge_bar = ttk.Frame(tr)
        badge_bar.grid(row=0, column=0, sticky="ew", padx=4, pady=4)
        self.state_badge = tk.Label(
            badge_bar,
            text="STATE: IDLE | SAFETY: NONE",
            bg=STATE_COLORS["IDLE"],
            fg="white",
            font=("Segoe UI", 11, "bold"),
            padx=10,
            pady=4,
        )
        self.state_badge.pack(side="left")
        self.conn_label = tk.Label(
            badge_bar, text="未连接 rosbridge", fg="#ef4444", font=("Segoe UI", 9, "bold"), padx=8
        )
        self.conn_label.pack(side="right")
        self.lidar_var = tk.StringVar(value="前向雷达: -- m | 停稳: --")
        ttk.Label(badge_bar, textvariable=self.lidar_var).pack(side="right", padx=8)

        self.cam_label = tk.Label(tr, text="等待 /camera/image_raw 视频流...", bg="#0f172a", fg="#94a3b8")
        self.cam_label.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)

        # Bottom-Left: Interaction & Task Log
        bl = ttk.LabelFrame(self.root, text="左下 · 交互与任务日志 (/hri/asr_text, /hri/task_cmd, 状态跃迁)")
        bl.grid(row=1, column=0, sticky="nsew", padx=6, pady=6)
        bl.rowconfigure(0, weight=1)
        bl.columnconfigure(0, weight=1)
        self.log_box = scrolledtext.ScrolledText(bl, state="disabled", wrap="word", font=("Consolas", 9))
        self.log_box.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        # Bottom-Right: Control Panel, Disaster Ledger & Telemetry
        br = ttk.LabelFrame(self.root, text="右下 · 指挥控制面板、灾情台账与遥测 (/system/metrics)")
        br.grid(row=1, column=1, sticky="nsew", padx=6, pady=6)
        br.rowconfigure(1, weight=1)
        br.columnconfigure(0, weight=1)

        btn_row = ttk.Frame(br)
        btn_row.grid(row=0, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(btn_row, text="开始巡检", command=lambda: self._send_cmd("start_patrol")).pack(side="left", padx=2)
        ttk.Button(btn_row, text="暂停", command=lambda: self._send_cmd("pause")).pack(side="left", padx=2)
        ttk.Button(btn_row, text="继续", command=lambda: self._send_cmd("resume")).pack(side="left", padx=2)
        ttk.Button(btn_row, text="返航", command=lambda: self._send_cmd("return_home")).pack(side="left", padx=2)

        self.estop_btn = tk.Button(
            btn_row,
            text="急停 (L0)",
            bg="#dc2626",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            command=lambda: self._send_cmd("estop"),
        )
        self.estop_btn.pack(side="left", padx=6)

        self.reset_btn = tk.Button(
            btn_row,
            text="人工复位急停",
            state="disabled",
            bg="#9ca3af",
            fg="white",
            command=self._on_reset_estop_click,
        )
        self.reset_btn.pack(side="left", padx=2)

        # Zone-targeted navigation row (navigate_to)
        nav_row = ttk.Frame(br)
        nav_row.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 4))
        ttk.Label(nav_row, text="定向导航:").pack(side="left", padx=(0, 4))
        self.zone_var = tk.StringVar(value=self._zone_ids[0])
        self.zone_combo = ttk.Combobox(
            nav_row, textvariable=self.zone_var, values=self._zone_ids, width=10, state="readonly"
        )
        self.zone_combo.pack(side="left", padx=2)
        ttk.Button(nav_row, text="前往该区域", command=self._on_navigate_zone).pack(side="left", padx=4)

        # Disaster Ledger Treeview
        br.rowconfigure(2, weight=1)
        cols = ("target_id", "class_id", "status", "interaction_state", "clues", "verified")
        self.ledger_tree = ttk.Treeview(br, columns=cols, show="headings", height=6)
        headers = {
            "target_id": "目标",
            "class_id": "类别",
            "status": "状态",
            "interaction_state": "交互",
            "clues": "求助线索",
            "verified": "人工核查",
        }
        widths = {"target_id": 55, "class_id": 95, "status": 80, "interaction_state": 85, "clues": 180, "verified": 65}
        for c in cols:
            self.ledger_tree.heading(c, text=headers[c])
            self.ledger_tree.column(c, width=widths[c], anchor="w")
        self.ledger_tree.grid(row=2, column=0, sticky="nsew", padx=4, pady=2)

        ledger_actions = ttk.Frame(br)
        ledger_actions.grid(row=3, column=0, sticky="ew", padx=4, pady=2)
        ttk.Button(ledger_actions, text="人工确认选中目标 (confirm_target)", command=self._on_confirm_target).pack(
            side="left"
        )
        ttk.Button(ledger_actions, text="查看证据图", command=self._on_preview_selected_evidence).pack(
            side="left", padx=4
        )
        self.hb_toggle_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            ledger_actions,
            text="5Hz 心跳 (host_bridge)",
            variable=self.hb_toggle_var,
            command=self._on_toggle_heartbeat,
        ).pack(side="right")

        self.metrics_var = tk.StringVar(
            value="RTF: -- | RTT: -- ms | Host RAM: --% | Host CPU: --% | WSL RAM: -- MiB"
        )
        self.metrics_label = tk.Label(
            br, textvariable=self.metrics_var, font=("Consolas", 9), anchor="w"
        )
        self.metrics_label.grid(row=4, column=0, sticky="ew", padx=4, pady=4)

    # ------------------------------------------------------------------
    # Button Handlers
    # ------------------------------------------------------------------
    def _send_cmd(self, cmd: str, params: Optional[dict] = None, operator_confirm: bool = False) -> None:
        try:
            payload = self.client.send_gui_cmd(cmd=cmd, params=params, operator_confirm=operator_confirm)
            self._append_log(f"[GUI -> /hri/gui_cmd] cmd={cmd} event_id={payload['event_id']}")
        except ValueError as exc:
            messagebox.showerror("指令校验失败", str(exc))

    def _on_reset_estop_click(self) -> None:
        if not self._latest_state.get("can_reset_estop"):
            messagebox.showwarning("无法复位", "当前尚未满足安全复位条件（心跳/传感器/前向无障碍）。")
            return
        confirmed = messagebox.askyesno(
            "人工复位急停确认",
            "请确认机器人周边环境安全、前向无障碍且通信正常。\n确定要解除 L0 急停锁定并恢复至 IDLE 吗？",
        )
        if confirmed:
            self._send_cmd("reset_estop", params={}, operator_confirm=True)

    def _on_navigate_zone(self) -> None:
        zone_id = self.zone_var.get().strip()
        if not zone_id:
            return
        self._send_cmd("navigate_to", params={"zone_id": zone_id})

    def _on_confirm_target(self) -> None:
        sel = self.ledger_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在灾情台账中选中一个目标。")
            return
        target_id = str(sel[0])
        self.ledger.mark_human_verified(target_id, True)
        self._refresh_ledger_tree()
        self._send_cmd("confirm_target", params={"target_id": target_id, "human_verified": True})

    def _on_preview_selected_evidence(self) -> None:
        sel = self.ledger_tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在灾情台账中选中一个目标。")
            return
        self._open_evidence_preview(str(sel[0]))

    def _open_evidence_preview(self, target_id: str) -> None:
        entry = self.ledger.entries.get(target_id)
        if entry is None:
            return
        resolved = resolve_evidence_path(entry.evidence_path)
        win = tk.Toplevel(self.root)
        win.title(f"目标 {entry.target_id} 证据预览")
        win.geometry("520x460")
        info = (
            f"目标: {entry.target_id} ({entry.class_id}) | 状态: {entry.status}\n"
            f"坐标: {entry.map_xy} | 置信度: {entry.score:.2f} | 交互: {entry.interaction_state}\n"
            f"线索: {'；'.join(entry.clues) if entry.clues else '暂无'}\n"
            f"证据路径: {resolved or entry.evidence_path or '--'}"
        )
        ttk.Label(win, text=info, justify="left").pack(anchor="w", padx=10, pady=8)
        if resolved is not None and resolved.is_file():
            try:
                img = Image.open(resolved)
                img.thumbnail((480, 320))
                self._evidence_preview_photo = ImageTk.PhotoImage(img)
                tk.Label(win, image=self._evidence_preview_photo, bg="#0f172a").pack(padx=10, pady=6)
                return
            except Exception as exc:
                ttk.Label(win, text=f"图像解码失败: {exc}", foreground="#dc2626").pack(padx=10, pady=12)
                return
        ttk.Label(
            win,
            text="本地暂未找到该证据图像文件（跨机运行或尚未抓拍保存）。",
            foreground="#64748b",
        ).pack(padx=10, pady=24)

    def _on_toggle_heartbeat(self) -> None:
        enabled = self.hb_toggle_var.get()
        self.client.set_heartbeat_enabled(enabled)
        self._append_log(f"[HEARTBEAT] host_bridge 5Hz 心跳已{'开启' if enabled else '暂停（>1s 将触发 L0 急停）'}")

    # ------------------------------------------------------------------
    # Incoming ROS Message Dispatch
    # ------------------------------------------------------------------
    def _poll_incoming(self) -> None:
        for _ in range(40):
            try:
                topic, data = self.client.incoming.get_nowait()
            except queue.Empty:
                break
            self._handle_message(topic, data)
        self.root.after(50, self._poll_incoming)

    def _handle_message(self, topic: str, data: object) -> None:
        if topic == "__connection__":
            ok = bool(data)
            self.conn_label.config(
                text=f"已连接 {self.client.url}" if ok else f"已断开 ({self.client.url})",
                fg="#16a34a" if ok else "#ef4444",
            )
            return
        if topic == "__error__":
            return
        if not isinstance(data, dict):
            return

        if topic == "/system/state":
            self._update_state(data)
        elif topic == "/system/metrics":
            self._update_metrics(data)
        elif topic == "/hazard/detections":
            entry = self.ledger.apply_detection(data)
            if entry is not None:
                self._refresh_ledger_tree()
                self._redraw_map_overlays()
        elif topic == "/hri/asr_text":
            role = data.get("source_role", "?")
            final_tag = "FINAL" if data.get("is_final") else "PARTIAL"
            text = data.get("text", "")
            self._append_log(f"[ASR:{role}/{final_tag}] {text}")
        elif topic == "/hri/task_cmd":
            reply = data.get("reply_text", "")
            cites = data.get("sop_citations") or []
            cite_str = f" | SOP: {', '.join(cites)}" if cites else ""
            self._append_log(f"[TASK:{data.get('action')}] {reply}{cite_str}")
            if self.ledger.apply_task_cmd(data) is not None:
                self._refresh_ledger_tree()
                self._redraw_map_overlays()
        elif topic == "/hri/victim_audio_req":
            self._append_log(
                f"[INQUIRY:{data.get('target_id')}/{data.get('session_id')}] {data.get('inquiry_text', '')}"
            )
        elif topic == "/map":
            self._render_map(data)
        elif topic == "/robot_pose":
            pos = (data.get("pose") or {}).get("position") or {}
            if "x" in pos and "y" in pos:
                self._trail.append((float(pos["x"]), float(pos["y"])))
                if len(self._trail) > 300:
                    self._trail = self._trail[-300:]
                self._redraw_map_overlays()
        elif topic == "/camera/image_raw":
            self._render_camera(data)

    def _update_state(self, data: dict) -> None:
        self._latest_state = data
        state = str(data.get("state", "IDLE"))
        level = str(data.get("safety_level", "NONE"))
        reason = data.get("estop_reason")
        reason_str = f" ({reason})" if reason else ""
        self.state_badge.config(
            text=f"STATE: {state} | SAFETY: {level}{reason_str}",
            bg=STATE_COLORS.get(state, "#334155"),
        )
        dist = data.get("min_lidar_dist_m")
        dist_str = f"{dist:.2f}" if isinstance(dist, (int, float)) else "--"
        stopped = "是" if data.get("robot_stopped") else "否"
        self.lidar_var.set(f"前向雷达: {dist_str} m | 停稳: {stopped}")

        can_reset = bool(data.get("can_reset_estop"))
        self.reset_btn.config(
            state="normal" if can_reset else "disabled",
            bg="#16a34a" if can_reset else "#9ca3af",
        )

        if state != self._last_logged_state:
            self._append_log(
                f"[STATE] {self._last_logged_state or 'INIT'} -> {state} (safety={level}, reason={reason})"
            )
            self._last_logged_state = state

    def _update_metrics(self, data: dict) -> None:
        sample = self.host_monitor.sample()
        enriched = dict(data)
        if enriched.get("host_ram_pct") is None and sample.ram_pct is not None:
            enriched["host_ram_pct"] = sample.ram_pct
        if enriched.get("host_cpu_pct") is None and sample.cpu_pct is not None:
            enriched["host_cpu_pct"] = sample.cpu_pct

        rtf = enriched.get("gazebo_rtf")
        rtt = enriched.get("bridge_rtt_ms")
        ram = enriched.get("host_ram_pct")
        cpu = enriched.get("host_cpu_pct")
        wsl = enriched.get("wsl_ram_mb")
        health = enriched.get("node_health") or {}
        ok_cnt = sum(1 for v in health.values() if v)

        ram_alert = isinstance(ram, (int, float)) and ram > 92.0
        rtf_alert = isinstance(rtf, (int, float)) and rtf < 0.7
        alert_tag = " [ADR-002 告警!]" if (ram_alert or rtf_alert) else ""
        self.metrics_var.set(
            f"RTF: {rtf if rtf is not None else '--'} | "
            f"RTT: {rtt if rtt is not None else '--'} ms | "
            f"Host RAM: {ram if ram is not None else '--'}% | "
            f"CPU: {cpu if cpu is not None else '--'}% | "
            f"WSL: {wsl if wsl is not None else '--'} MiB | "
            f"Nodes: {ok_cnt}/{len(health)}{alert_tag}"
        )
        self.metrics_label.config(fg="#dc2626" if (ram_alert or rtf_alert) else "#111827")

        try:
            self.metrics_logger.write(enriched)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # Rendering Helpers
    # ------------------------------------------------------------------
    def _world_to_canvas(self, wx: float, wy: float) -> Tuple[float, float]:
        cw = max(1, self.map_canvas.winfo_width())
        ch = max(1, self.map_canvas.winfo_height())
        if self._map_info:
            res = float(self._map_info.get("resolution", 0.25))
            w = int(self._map_info.get("width", 40))
            h = int(self._map_info.get("height", 34))
            ox = float((self._map_info.get("origin") or {}).get("position", {}).get("x", -5.0))
            oy = float((self._map_info.get("origin") or {}).get("position", {}).get("y", -4.25))
            gx = (wx - ox) / max(res * w, 1e-6)
            gy = 1.0 - (wy - oy) / max(res * h, 1e-6)
            return gx * cw, gy * ch
        return (wx + 5.0) / 10.0 * cw, (1.0 - (wy + 4.25) / 8.5) * ch

    def _render_map(self, msg: dict) -> None:
        info = msg.get("info") or {}
        grid = msg.get("data") or []
        w = int(info.get("width", 0))
        h = int(info.get("height", 0))
        if w <= 0 or h <= 0 or len(grid) < w * h:
            return
        self._map_info = info
        img = Image.new("RGB", (w, h))
        pixels = []
        for val in grid[: w * h]:
            if val < 0:
                pixels.append((30, 41, 59))
            elif val >= 50:
                pixels.append((226, 232, 240))
            else:
                pixels.append((15, 23, 42))
        img.putdata(pixels)
        img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        cw = max(240, self.map_canvas.winfo_width())
        ch = max(180, self.map_canvas.winfo_height())
        img = img.resize((cw, ch), Image.Resampling.NEAREST)
        self._map_photo = ImageTk.PhotoImage(img)
        self.map_canvas.delete("map_bg")
        self.map_canvas.create_image(0, 0, anchor="nw", image=self._map_photo, tags="map_bg")
        self.map_canvas.tag_lower("map_bg")
        self._redraw_map_overlays()

    def _redraw_map_overlays(self) -> None:
        self.map_canvas.delete("overlay")
        self._marker_canvas_ids.clear()
        if len(self._trail) >= 2:
            pts = []
            for wx, wy in self._trail:
                cx, cy = self._world_to_canvas(wx, wy)
                pts.extend([cx, cy])
            self.map_canvas.create_line(*pts, fill="#38bdf8", width=2, tags="overlay")
        if self._trail:
            rx, ry = self._world_to_canvas(*self._trail[-1])
            self.map_canvas.create_oval(rx - 5, ry - 5, rx + 5, ry + 5, fill="#22c55e", outline="white", tags="overlay")

        for tid, entry in self.ledger.entries.items():
            if entry.map_xy is None:
                continue
            cx, cy = self._world_to_canvas(entry.map_xy[0], entry.map_xy[1])
            color = "#f59e0b" if entry.status == "needs_review" else "#ef4444"
            oid = self.map_canvas.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, fill=color, outline="white", tags="overlay")
            self._marker_canvas_ids[oid] = tid
            self.map_canvas.create_text(
                cx + 10, cy - 10, text=tid, fill="white", font=("Segoe UI", 9, "bold"), tags="overlay"
            )

    def _on_map_click(self, event) -> None:
        items = self.map_canvas.find_overlapping(event.x - 10, event.y - 10, event.x + 10, event.y + 10)
        for oid in items:
            tid = self._marker_canvas_ids.get(oid)
            if tid and tid in self.ledger.entries:
                e = self.ledger.entries[tid]
                self.map_detail_var.set(
                    f"目标 {e.target_id} ({e.class_id}) | 坐标={e.map_xy} | 置信度={e.score:.2f} | "
                    f"交互={e.interaction_state} | 证据={e.evidence_path}"
                )
                self._open_evidence_preview(tid)
                return

    def _render_camera(self, msg: dict) -> None:
        now = time.monotonic()
        if (now - self._last_cam_render_mono) < 0.08:  # ~12.5 Hz cap
            return
        self._last_cam_render_mono = now
        w = int(msg.get("width", 0))
        h = int(msg.get("height", 0))
        raw_b64 = msg.get("data")
        if w <= 0 or h <= 0 or not isinstance(raw_b64, str):
            return
        try:
            raw_bytes = base64.b64decode(raw_b64)
            img = Image.frombytes("RGB", (w, h), raw_bytes)
            img = img.resize((420, 260), Image.Resampling.BILINEAR)
            self._cam_photo = ImageTk.PhotoImage(img)
            self.cam_label.config(image=self._cam_photo, text="")
        except Exception:
            pass

    def _refresh_ledger_tree(self) -> None:
        existing = set(self.ledger_tree.get_children())
        for tid, e in self.ledger.entries.items():
            values = (
                e.target_id,
                e.class_id,
                e.status,
                e.interaction_state,
                "；".join(e.clues) if e.clues else "--",
                "已核查" if e.human_verified else "未核查",
            )
            if tid in existing:
                self.ledger_tree.item(tid, values=values)
            else:
                self.ledger_tree.insert("", "end", iid=tid, values=values)

    def _append_log(self, line: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.log_box.config(state="normal")
        self.log_box.insert("end", f"[{ts}] {line}\n")
        self.log_box.see("end")
        self.log_box.config(state="disabled")


def main() -> int:
    parser = argparse.ArgumentParser(description="RescueBot-HRI M6 4-Panel Commander GUI")
    parser.add_argument("--url", default=DEFAULT_ROSBRIDGE_URL, help="rosbridge WebSocket URL")
    parser.add_argument("--demo", action="store_true", help="start local rosbridge stub backed by ArbitratorCore")
    parser.add_argument("--metrics-log", type=Path, default=None, help="optional JSONL file path to log /system/metrics (also writes sidecar .csv)")
    parser.add_argument("--metrics-csv", type=Path, default=None, help="optional explicit CSV file path to log /system/metrics")
    args = parser.parse_args()

    stub = None
    url = args.url
    if args.demo:
        from local_stub_server import LocalRosbridgeStub

        stub = LocalRosbridgeStub(host="127.0.0.1", port=9090, enable_synthetic_media=True)
        stub.start()
        url = f"ws://127.0.0.1:{stub.actual_port}"

    root = tk.Tk()
    client = RosbridgeClient(url=url, heartbeat_hz=5.0)
    app = RescueBotCommanderGUI(
        root=root,
        client=client,
        metrics_log_path=args.metrics_log,
        metrics_csv_path=args.metrics_csv,
    )

    def _on_close() -> None:
        client.stop()
        if stub is not None:
            stub.stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
