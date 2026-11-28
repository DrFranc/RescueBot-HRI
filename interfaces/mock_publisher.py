"""Generate one contract-valid fixture per selected topic for module testing."""

import argparse
import asyncio
import json
import sys
import time
from uuid import uuid4

if __package__:
    from .validate_contract import TOPIC_FIELDS, load_contract_examples, validate
else:
    from validate_contract import TOPIC_FIELDS, load_contract_examples, validate

ROSBRIDGE_URL = "ws://127.0.0.1:9090"
ROS_TYPE = "std_msgs/msg/String"

MOCK_VALUES = {
    "/hazard/detections": {
        "status": "needs_review",
        "review_reason": "invalid_depth",
        "map_xy": None,
        "evidence_path": "mock/V01.jpg",
        "victim_audio_id": None,
    },
    "/hri/gesture_event": {"gesture": "Thumb_Up"},
    "/hri/asr_text": {"text": "联调测试，请报告当前状态。", "is_final": False},
    "/hri/tts_text": {"text": "联调测试播报。", "priority": "normal", "interrupt_current": False},
    "/hri/victim_audio_req": {"inquiry_text": "联调测试询问。"},
    "/hri/task_cmd": {
        "action": "query_status",
        "params": {},
        "validated": False,
        "reply_text": "联调测试回复。",
        "sop_citations": [],
    },
    "/hri/gui_cmd": {"cmd": "pause", "operator_confirm": False},
    "/system/heartbeat": {"client_id": "m6_gui"},
    "/system/state": {
        "state": "IDLE",
        "prev_state": "IDLE",
        "safety_level": "NONE",
        "min_lidar_dist_m": None,
        "active_task_id": None,
        "active_target_id": None,
    },
}


def make_messages(topics):
    templates = {}
    for topic, example in load_contract_examples():
        templates.setdefault(topic, example)

    ts_ms = time.time_ns() // 1_000_000
    run_id = f"mock-{uuid4().hex}"
    for topic in topics:
        if topic not in templates:
            raise ValueError(f"No contract example for {topic}")
        payload = {**templates[topic], **MOCK_VALUES.get(topic, {}), "ts_ms": ts_ms}
        for key in ("event_id", "task_id"):
            if key in payload:
                payload[key] = f"{run_id}-{topic.rsplit('/', 1)[-1]}"
        for key in ("session_id", "trace_id"):
            if key in payload:
                role = "victim" if topic == "/hri/victim_audio_req" else "commander"
                payload[key] = f"{run_id}-{role}"
        if topic == "/system/heartbeat":
            payload["seq"] = ts_ms
        if topic == "/system/metrics":
            # Metrics are unset because fixtures contain no measurements.
            payload.update(dict.fromkeys(TOPIC_FIELDS[topic]))
            payload["node_health"] = {}
        validate(topic, payload)
        yield topic, payload


def compact_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


async def publish(messages):
    # Offline dry-run must also work in a standard-library-only environment.
    try:
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException
    except ImportError as error:
        raise RuntimeError('Install the bridge client with python -m pip install "websockets==15.0.1"') from error

    try:
        async with connect(ROSBRIDGE_URL, open_timeout=5, proxy=None, compression=None) as ws:
            for topic, payload in messages:
                await ws.send(compact_json({"op": "advertise", "topic": topic, "type": ROS_TYPE}))
                await ws.send(compact_json({
                    "op": "publish",
                    "topic": topic,
                    "msg": {"data": compact_json(payload)},
                }))
    except (OSError, TimeoutError, WebSocketException) as error:
        raise RuntimeError(f"WebSocket error at {ROSBRIDGE_URL}: {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--topic", choices=TOPIC_FIELDS, help="send one fixture for this topic")
    selection.add_argument("--all", action="store_true", help="send one fixture per custom topic")
    parser.add_argument("--dry-run", action="store_true", help="validate and print without importing websockets")
    args = parser.parse_args()

    try:
        topics = TOPIC_FIELDS if args.all else (args.topic,)
        messages = list(make_messages(topics))
        if args.dry_run:
            for topic, payload in messages:
                print(f"OK {topic} {compact_json(payload)}")
        else:
            asyncio.run(publish(messages))
            for topic, payload in messages:
                print(f"SENT {topic} {compact_json(payload)}")
    except (OSError, RuntimeError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
