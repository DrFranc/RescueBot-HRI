"""M5 high-level task brain. No ROS 2 dependency or low-level velocity output."""
from __future__ import annotations

import importlib.util
import json
import math
import os
from pathlib import Path
import re
import time
import uuid
from urllib import request

ROOT = Path(__file__).resolve().parents[2]
ZONES_FILE = ROOT / "interfaces" / "zones.json"
spec = importlib.util.spec_from_file_location("rescuebot_contract", ROOT / "interfaces" / "validate_contract.py")
contract = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(contract)

ACTIONS = ("navigate_to", "start_patrol", "pause", "resume", "return_home",
           "query_status", "query_sop", "update_victim_record", "reject")
MOTION = {"navigate_to", "start_patrol", "pause", "resume", "return_home"}
NO_RESPONSE = {"timeout_no_response", "low_snr_rejected"}


def now_ms() -> int:
    return int(time.time() * 1000)


def load_env() -> None:
    """Read only this module's local .env, without overriding process variables."""
    path = Path(__file__).with_name(".env")
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class Zones:
    def __init__(self, path: Path = ZONES_FILE):
        self.path = Path(path)

    def read(self) -> dict:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        contract.validate_zones(data)
        return data

    def resolve(self, phrase: str, data: dict) -> list[str]:
        hits = []
        phrase_lower = phrase.lower()
        for zone_id, zone in data["zones"].items():
            matches = [phrase_lower.find(value.lower()) for value in [zone_id, *zone["aliases"]]]
            positions = [position for position in matches if position >= 0]
            if positions:
                hits.append((min(positions), zone_id))
        return [zone_id for _, zone_id in sorted(hits)]

    def check(self, action: str, params: dict) -> dict:
        data = self.read()  # Reload for every command; M1's merged file takes effect immediately.
        bounds = data["bounds_xy"]
        if action == "navigate_to":
            if not ("zone_id" in params or "goal_xy" in params):
                raise ValueError("请提供有效区域或地图坐标")
            if "zone_id" in params and params["zone_id"] not in data["zones"]:
                raise ValueError("未知区域")
        if action == "start_patrol":
            if not params.get("zones") or any(z not in data["zones"] for z in params["zones"]):
                raise ValueError("巡检区域缺失或未知")
        if "goal_xy" in params:
            xy = params["goal_xy"]
            if (not isinstance(xy, list) or len(xy) not in (2, 3)
                    or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in xy)):
                raise ValueError("goal_xy 必须为 2 或 3 个有限数值")
            if not (bounds["min_x"] <= xy[0] <= bounds["max_x"]
                    and bounds["min_y"] <= xy[1] <= bounds["max_y"]):
                raise ValueError("坐标超出地图边界")
            # M1 has verified only the shared home/waypoints with Nav2. Bounds alone
            # cannot prove an arbitrary free coordinate is reachable.
            verified = [(data["home"]["x"], data["home"]["y"])]
            verified += [(p["x"], p["y"]) for zone in data["zones"].values()
                         for p in zone["waypoints"]]
            if not any(abs(xy[0] - x) < 1e-6 and abs(xy[1] - y) < 1e-6 for x, y in verified):
                raise ValueError("该坐标未列入 M1 已核验航点，不能确认可达")
        return params


def _ngrams(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]", text.lower())
    chars = "".join(words)
    return set(words) | {chars[i:i + 2] for i in range(max(0, len(chars) - 1))}


class SopIndex:
    """Small local sparse-vector + keyword hybrid index; every hit retains its source."""
    def __init__(self, directory: Path | None = None):
        assets = Path(os.getenv("RESCUEBOT_ASSETS_DIR", r"C:\rescuebot_assets"))
        self.directory = directory or assets / "sop_kb"
        self.seed_directory = Path(__file__).with_name("sop_seed")

    def search(self, query: str, limit: int = 3) -> list[tuple[str, str]]:
        files = sorted(path for path in self.directory.rglob("*")
                       if path.is_file() and path.suffix.lower() in (".txt", ".md")) if self.directory.is_dir() else []
        if not files:
            files = sorted(path for path in self.seed_directory.rglob("*")
                           if path.is_file() and path.suffix.lower() in (".txt", ".md"))
        q = _ngrams(query)
        scored = []
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            source_url = next((line.strip() for line in text.splitlines() if line.strip().startswith("https://")), "")
            chunks = re.split(r"\n\s*\n", text)
            for i, chunk in enumerate(chunks, 1):
                chunk = chunk.strip()
                if not chunk or not re.search(r"[\u4e00-\u9fff]", chunk) or chunk.startswith("https://"):
                    continue
                if all(line.startswith(("#", "来源：", "https://")) for line in chunk.splitlines()):
                    continue
                v = _ngrams(chunk)
                overlap = len(q & v)
                cosine = overlap / math.sqrt(max(1, len(q) * len(v)))
                keywords = sum(1 for token in q if len(token) > 1 and token in chunk.lower())
                score = cosine + 0.03 * keywords
                if score > 0:
                    source = f"{path.name}#段{i}" + (f" {source_url}" if source_url else "")
                    scored.append((score, source, chunk[:500]))
        return [(source, chunk) for _, source, chunk in sorted(scored, reverse=True)[:limit]]


class CloudTools:
    """OpenAI-compatible chat completions tool calling; returns None on transport failure."""
    def __init__(self):
        load_env()

    def choose(self, text: str, zones: dict) -> dict | None:
        key = os.getenv("RESCUEBOT_API_KEY") or os.getenv("OPENAI_API_KEY")
        model = os.getenv("RESCUEBOT_MODEL")
        if not key or not model:
            return None
        url = os.getenv("RESCUEBOT_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
        tools = [{"type": "function", "function": {"name": name,
                  "description": "High-level rescue task; never control velocity or reset ESTOP",
                  "parameters": {"type": "object", "properties": {
                      "zone_id": {"type": "string"}, "zones": {"type": "array", "items": {"type": "string"}},
                      "goal_xy": {"type": "array", "items": {"type": "number"}},
                      "reason": {"type": "string"}, "return_after": {"type": "boolean"}},
                      "additionalProperties": False}}} for name in ACTIONS if name != "update_victim_record"]
        zone_guide = "; ".join(f"{zone_id}: {', '.join(zone['aliases'])}"
                               for zone_id, zone in zones["zones"].items())
        body = {"model": model, "messages": [
            {"role": "system", "content": "Choose exactly one high-level tool. Zone IDs and aliases: " + zone_guide + ". Never claim to reset ESTOP. Do not invent coordinates."},
            {"role": "user", "content": text}], "tools": tools, "tool_choice": "required", "temperature": 0}
        req = request.Request(url, data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with request.urlopen(req, timeout=5) as response:
                obj = json.load(response)
            calls = obj["choices"][0]["message"].get("tool_calls", [])
            if len(calls) != 1 or calls[0]["function"]["name"] not in ACTIONS:
                return None
            return {"action": calls[0]["function"]["name"], "params": json.loads(calls[0]["function"]["arguments"])}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return None


class Brain:
    def __init__(self, zones: Zones | None = None, cloud: CloudTools | None = None,
                 sop: SopIndex | None = None):
        self.zones = zones or Zones()
        self.cloud = cloud or CloudTools()
        self.sop = sop or SopIndex()
        self.last_victim_target: str | None = None
        self.targets: dict[str, dict] = {}
        self.system_state: dict | None = None
        self.events: list[dict] = []
        self.active_inquiry: dict[str, str] = {}
        # Provisional local threshold; team must freeze the evaluation value before Gate 2.
        self.min_asr_confidence = float(os.getenv("RESCUEBOT_MIN_ASR_CONFIDENCE", "0.5"))
        if not 0 <= self.min_asr_confidence <= 1:
            raise ValueError("RESCUEBOT_MIN_ASR_CONFIDENCE must be within [0, 1]")

    def command(self, text: str, trace_id: str | None = None) -> dict:
        data = self.zones.read()
        text = text.strip()
        # Safety words must bypass a slow or misleading cloud response.
        safety_text = any(x in text.lower() for x in ("解除急停", "复位急停", "急停", "紧急停止", "reset_estop", "estop"))
        proposal = (self._fallback(text, data) if safety_text or not text else
                    self.cloud.choose(text, data) or self._fallback(text, data))
        action, params = proposal["action"], proposal.get("params", {})
        try:
            if action not in ACTIONS or action == "update_victim_record" or not isinstance(params, dict):
                raise ValueError("非法动作或参数")
            if action in MOTION and safety_text:
                raise ValueError("急停及复位由安全仲裁器处理，任务大脑不能操作")
            if action in MOTION and self.system_state and self.system_state["estop_locked"]:
                raise ValueError("系统急停已锁定，请先通过 GUI 确认复位")
            if action == "navigate_to" and "zone_id" not in params and "goal_xy" not in params and self.last_victim_target and "刚才" in text:
                point = self.targets.get(self.last_victim_target, {}).get("map_xy")
                if point:
                    candidates = [(math.dist(point, [wp["x"], wp["y"]]), zone_id)
                                  for zone_id, zone in data["zones"].items()
                                  for wp in zone["waypoints"]]
                    params = {"zone_id": min(candidates)[1]}
            self.zones.check(action, params)
            validated = action != "reject"
            reply = "已校验指令" if validated else "无法执行该请求，请明确有效区域或操作"
        except (ValueError, TypeError, KeyError) as error:
            action, params, validated, reply = "reject", {}, False, str(error)
        citations = []
        if action == "query_sop":
            hits = self.sop.search(text)
            citations = [source for source, _ in hits]
            reply = ("仅供辅助参考，不作医疗诊断。" + " ".join(f"[{src}] {chunk}" for src, chunk in hits)
                     if hits else "本地没有可引用的 SOP 资料，请人工核查；不作医疗诊断。")
        elif action == "query_status":
            status = (f"当前系统状态 {self.system_state['state']}，急停锁定 {self.system_state['estop_locked']}。"
                      if self.system_state else "尚未收到 M6 /system/state。")
            reply = f"已记录目标 {', '.join(sorted(self.targets)) or '无'}。" + status
        return self._packet(trace_id or f"cmd-{uuid.uuid4().hex[:12]}", "commander", action,
                            params, validated, reply, citations)

    def _fallback(self, text: str, data: dict) -> dict:
        if any(x in text.lower() for x in ("解除急停", "复位急停", "急停", "紧急停止", "reset_estop", "estop")):
            return {"action": "reject", "params": {}}
        for words, action in [(('暂停', '停下'), 'pause'), (('继续', '恢复'), 'resume'),
                              (('状态', '进度'), 'query_status'), (('SOP', '处置建议', '救援指南'), 'query_sop')]:
            if any(word.lower() in text.lower() for word in words):
                return {"action": action, "params": {}}
        zones = self.zones.resolve(text, data)
        if any(word in text for word in ('巡检', '巡逻')) and zones:
            params = {"zones": zones}
            if "返航" in text or "返回起点" in text:
                params["return_after"] = True
            return {"action": "start_patrol", "params": params}
        if any(word in text for word in ('去', '前往', '导航')) and len(zones) == 1:
            return {"action": "navigate_to", "params": {"zone_id": zones[0]}}
        if "刚才" in text and self.last_victim_target:
            return {"action": "navigate_to", "params": {}}
        if any(word in text for word in ('返航', '回家', '返回起点')):
            return {"action": "return_home", "params": {}}
        return {"action": "reject", "params": {}}

    def handle_detection(self, payload: dict) -> None:
        contract.validate("/hazard/detections", payload)
        if payload["status"] == "confirmed" and payload["map_xy"] is not None:
            target = payload["target_id"]
            self.targets.setdefault(target, {}).update({"map_xy": payload["map_xy"]})
            if payload["class_id"] in ("victim_marker", "victim_person"):
                self.last_victim_target = target

    def handle_asr(self, payload: dict) -> dict | None:
        contract.validate("/hri/asr_text", payload)
        if not payload["is_final"]:
            return None
        if payload["source_role"] == "commander":
            if payload["audio_status"] != "ok" or payload["confidence"] < self.min_asr_confidence:
                return self._packet(payload["session_id"], "commander", "reject", {}, False,
                                    "语音不清晰，请重试", [])
            return self.command(payload["text"], payload["session_id"])
        target = payload["target_id"]
        if self.active_inquiry.get(target) != payload["session_id"]:
            return None  # Stale or unrelated victim audio must not update the ledger.
        good = (payload["audio_status"] == "ok"
                and payload["confidence"] >= self.min_asr_confidence
                and bool(payload["text"].strip()))
        clues = [payload["text"].strip()] if good else []
        state = "responded" if good else "no_response"
        self.targets.setdefault(target, {}).update({"clues": clues, "interaction_state": state})
        self.last_victim_target = target
        self.active_inquiry.pop(target, None)
        reply = f"目标{target}已记录求助线索，待人工核查" if good else f"目标{target}未检测到有效回应，待核查"
        return self._packet(payload["session_id"], "victim_sim", "update_victim_record",
                            {"target_id": target, "clues": clues, "interaction_state": state}, True, reply, [])

    def register_inquiry(self, session_id: str, target_id: str) -> None:
        if not session_id or not target_id:
            raise ValueError("session_id and target_id are required")
        self.active_inquiry[target_id] = session_id

    def handle_system_state(self, payload: dict) -> None:
        contract.validate("/system/state", payload)
        self.system_state = payload

    def _packet(self, trace_id: str, role: str, action: str, params: dict,
                validated: bool, reply: str, citations: list[str]) -> dict:
        packet = {"schema_version": "1.0", "task_id": f"task-{uuid.uuid4().hex}",
                  "trace_id": trace_id, "source_role": role, "action": action,
                  "params": params, "validated": validated, "ttl_ms": 10000,
                  "reply_text": reply, "sop_citations": citations, "ts_ms": now_ms()}
        contract.validate("/hri/task_cmd", packet)
        self.events.append(packet)
        return packet
