"""Validate the JSON payloads of RescueBot-HRI's custom ROS 2 topics."""

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Callable, NamedTuple

CONTRACT_PATH = Path(__file__).with_name("CONTRACT.md")
ZONES_PATH = Path(__file__).with_name("zones.json")
SCHEMA_VERSION = "1.0"


class Field(NamedTuple):
    description: str
    matches: Callable[[object], bool]


STRING = Field("a string", lambda value: isinstance(value, str))
NON_EMPTY_STRING = Field("a non-empty string", lambda value: isinstance(value, str) and bool(value))
INTEGER = Field("an integer", lambda value: type(value) is int)
NUMBER = Field(
    "a finite number",
    lambda value: type(value) is int or (type(value) is float and math.isfinite(value)),
)
BOOLEAN = Field("a boolean", lambda value: type(value) is bool)
OBJECT = Field("an object", lambda value: isinstance(value, dict))
CONFIDENCE = Field("a number in [0, 1]", lambda value: NUMBER.matches(value) and 0 <= value <= 1)
XY = Field(
    "an array of two finite numbers",
    lambda value: isinstance(value, list) and len(value) == 2 and all(map(NUMBER.matches, value)),
)
GOAL_XY = Field(
    "an array of two or three finite numbers",
    lambda value: isinstance(value, list) and len(value) in (2, 3) and all(map(NUMBER.matches, value)),
)


def enum(*values):
    return Field("one of " + ", ".join(values), lambda value: value in values)


def nullable(field):
    return Field(field.description + " or null", lambda value: value is None or field.matches(value))


def array_of(field):
    return Field(
        "an array with each item " + field.description,
        lambda value: isinstance(value, list) and all(map(field.matches, value)),
    )


SCHEMA = enum(SCHEMA_VERSION)
ROLES = enum("commander", "victim_sim")
STATES = enum("IDLE", "EXPLORING", "NAVIGATING", "INTERACTING", "PAUSED", "RETURNING", "ESTOP")
INTERACTION_STATES = enum("unvisited", "interacting", "responded", "no_response")
VICTIM_TERMINAL_STATES = enum("responded", "no_response")
STRING_ARRAY = array_of(STRING)
NULLABLE_STRING = nullable(STRING)
NULLABLE_NUMBER = nullable(NUMBER)
COMMON_FIELDS = {"schema_version": SCHEMA, "ts_ms": INTEGER}

TOPIC_FIELDS = {
    "/hazard/detections": {
        "event_id": STRING,
        "target_id": STRING,
        "class_id": enum(
            "victim_marker", "victim_person", "hazard_fire", "hazard_chemical", "hazard_collapse", "unknown"
        ),
        "status": enum("confirmed", "needs_review"),
        "review_reason": nullable(enum("invalid_depth", "tf_missing", "low_confidence")),
        "map_xy": nullable(XY),
        "score": CONFIDENCE,
        "pose_cue": enum("standing", "crouching", "fallen", "unknown"),
        "evidence_path": STRING,
        "victim_audio_id": NULLABLE_STRING,
        "interaction_state": INTERACTION_STATES,
    },
    "/hri/gesture_event": {
        "event_id": STRING,
        "gesture": enum("Open_Palm", "Closed_Fist", "Thumb_Up", "Victory", "Thumb_Down", "None"),
        "confidence": CONFIDENCE,
        "fsm_state": enum("ACTIVE"),
        "hold_ms": INTEGER,
    },
    "/hri/asr_text": {
        "session_id": STRING,
        "source_role": ROLES,
        "target_id": NULLABLE_STRING,
        "text": STRING,
        "confidence": CONFIDENCE,
        "is_final": BOOLEAN,
        "is_barge_in": BOOLEAN,
        "audio_status": enum("ok", "timeout_no_response", "low_snr_rejected"),
        "snr_db": NULLABLE_NUMBER,
    },
    "/hri/tts_text": {
        "session_id": STRING,
        "target_role": ROLES,
        "text": STRING,
        "priority": enum("normal", "alert", "estop"),
        "interrupt_current": BOOLEAN,
        "cancel_only": BOOLEAN,
    },
    "/hri/victim_audio_req": {
        "session_id": STRING,
        "target_id": STRING,
        "inquiry_text": STRING,
        "timeout_ms": INTEGER,
    },
    "/hri/task_cmd": {
        "task_id": STRING,
        "trace_id": STRING,
        "source_role": ROLES,
        "action": enum(
            "navigate_to", "start_patrol", "pause", "resume", "return_home",
            "query_status", "query_sop", "update_victim_record", "reject",
        ),
        "params": OBJECT,
        "validated": BOOLEAN,
        "ttl_ms": INTEGER,
        "reply_text": STRING,
        "sop_citations": STRING_ARRAY,
    },
    "/hri/gui_cmd": {
        "event_id": STRING,
        "cmd": enum(
            "estop", "reset_estop", "pause", "resume", "return_home", "start_patrol", "confirm_target", "navigate_to"
        ),
        "params": OBJECT,
        "operator_confirm": BOOLEAN,
    },
    "/system/heartbeat": {
        "client_id": enum("host_bridge", "m3_gesture", "m4_speech", "m5_brain", "m6_gui"),
        "seq": INTEGER,
    },
    "/system/state": {
        "state": STATES,
        "prev_state": STATES,
        "safety_level": enum("L0", "L1", "L2", "L3", "NONE"),
        "estop_locked": BOOLEAN,
        "estop_reason": NULLABLE_STRING,
        "can_reset_estop": BOOLEAN,
        "min_lidar_dist_m": NULLABLE_NUMBER,
        "active_task_id": NULLABLE_STRING,
        "active_target_id": NULLABLE_STRING,
        "robot_stopped": BOOLEAN,
    },
    "/system/metrics": {
        "gazebo_rtf": NULLABLE_NUMBER,
        "bridge_rtt_ms": NULLABLE_NUMBER,
        "host_ram_pct": NULLABLE_NUMBER,
        "host_cpu_pct": NULLABLE_NUMBER,
        "wsl_ram_mb": NULLABLE_NUMBER,
        "m2_fps": NULLABLE_NUMBER,
        "m3_fps": NULLABLE_NUMBER,
        "m3_p95_ms": NULLABLE_NUMBER,
        "m4_asr_rtf": NULLABLE_NUMBER,
        "node_health": OBJECT,
    },
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_fields(payload, fields, path, *, optional=(), allow_extra=False):
    require(OBJECT.matches(payload), f"{path}: expected an object")
    for name, field in fields.items():
        if name in optional and name not in payload:
            continue
        require(name in payload, f"{path}.{name}: missing required field")
        require(field.matches(payload[name]), f"{path}.{name}: expected {field.description}")
    if not allow_extra:
        extra = payload.keys() - fields.keys()
        require(not extra, f"{path}: unexpected fields {', '.join(sorted(map(str, extra)))}")


def validate_detection(payload):
    if payload["status"] == "confirmed":
        require(payload["review_reason"] is None, "review_reason must be null for confirmed detections")
        require(payload["map_xy"] is not None, "map_xy is required for confirmed detections")
    else:
        require(payload["review_reason"] is not None, "review_reason is required for needs_review detections")
        require(payload["map_xy"] is None, "map_xy must be null for needs_review detections")
    if payload["class_id"] not in {"victim_marker", "victim_person"}:
        require(payload["victim_audio_id"] is None, "victim_audio_id must be null for non-victim detections")


def validate_asr(payload):
    if payload["source_role"] == "commander":
        require(payload["target_id"] is None, "target_id must be null for commander speech")
    else:
        require(bool(payload["target_id"]), "target_id is required for victim_sim speech")
        require(not payload["is_barge_in"], "is_barge_in requires commander speech")
    if payload["audio_status"] == "timeout_no_response":
        require(payload["text"] == "", "text must be empty on timeout_no_response")


def validate_task(payload):
    action = payload["action"]
    params = payload["params"]
    if action == "update_victim_record":
        require(payload["source_role"] == "victim_sim", "source_role must be victim_sim for update_victim_record")
        require(bool(payload["trace_id"]), "trace_id must carry the active inquiry session_id")
        check_fields(
            params,
            {"target_id": NON_EMPTY_STRING, "clues": STRING_ARRAY, "interaction_state": VICTIM_TERMINAL_STATES},
            "params",
            allow_extra=True,
        )
        return

    require(payload["source_role"] == "commander", f"source_role must be commander for {action}")
    if action == "navigate_to":
        require("zone_id" in params or "goal_xy" in params, "params needs zone_id or goal_xy for navigate_to")
        check_fields(
            params, {"zone_id": STRING, "goal_xy": GOAL_XY}, "params",
            optional=("zone_id", "goal_xy"), allow_extra=True,
        )
    elif action == "start_patrol":
        check_fields(
            params, {"zones": STRING_ARRAY, "goal_xy": GOAL_XY}, "params",
            optional=("goal_xy",), allow_extra=True,
        )


def validate(topic: str, payload: object) -> None:
    """Raise ValueError on a contract violation in a single payload."""
    fields = TOPIC_FIELDS.get(topic)
    require(fields is not None, f"Unknown custom topic: {topic}")
    optional = ("snr_db",) if topic == "/hri/asr_text" else ()
    check_fields(payload, {**COMMON_FIELDS, **fields}, topic, optional=optional)

    try:
        if topic == "/hazard/detections":
            validate_detection(payload)
        elif topic == "/hri/asr_text":
            validate_asr(payload)
        elif topic == "/hri/tts_text":
            require(payload["cancel_only"] or payload["text"] != "", "empty text requires cancel_only=true")
        elif topic == "/hri/task_cmd":
            validate_task(payload)
        elif topic == "/hri/gui_cmd":
            if payload["cmd"] == "reset_estop":
                require(payload["operator_confirm"], "operator_confirm must be true for reset_estop")
            if payload["cmd"] == "confirm_target":
                check_fields(
                    payload["params"], {"target_id": STRING, "human_verified": BOOLEAN}, "params", allow_extra=True
                )
        elif topic == "/system/metrics":
            for node, healthy in payload["node_health"].items():
                require(isinstance(node, str) and BOOLEAN.matches(healthy), "node_health must map strings to booleans")
    except ValueError as error:
        raise ValueError(f"{topic}: {error}") from error


def validate_zones(payload):
    check_fields(
        payload,
        {"schema_version": SCHEMA, "map_frame": enum("map"), "bounds_xy": OBJECT, "home": OBJECT, "zones": OBJECT},
        "zones.json",
    )
    pose_fields = {key: NUMBER for key in ("x", "y", "yaw")}
    bounds_fields = {key: NUMBER for key in ("min_x", "max_x", "min_y", "max_y")}
    bounds = payload["bounds_xy"]
    check_fields(bounds, bounds_fields, "bounds_xy")
    require(
        bounds["min_x"] < bounds["max_x"] and bounds["min_y"] < bounds["max_y"],
        "bounds_xy: min_x < max_x and min_y < max_y required",
    )

    def require_in_bounds(pose, path):
        require(
            bounds["min_x"] <= pose["x"] <= bounds["max_x"] and bounds["min_y"] <= pose["y"] <= bounds["max_y"],
            f"{path}: coordinates ({pose['x']}, {pose['y']}) fall outside bounds_xy",
        )

    check_fields(payload["home"], {"name": STRING, **pose_fields}, "home")
    require_in_bounds(payload["home"], "home")
    require(bool(payload["zones"]), "zones: must contain at least one zone")
    for zone_id, zone in payload["zones"].items():
        path = f"zones.{zone_id}"
        check_fields(zone, {"aliases": STRING_ARRAY, "waypoints": array_of(OBJECT)}, path)
        require(bool(zone["waypoints"]), f"{path}.waypoints: must contain at least one waypoint")
        for index, waypoint in enumerate(zone["waypoints"]):
            check_fields(waypoint, pose_fields, f"{path}.waypoints[{index}]")
            require_in_bounds(waypoint, f"{path}.waypoints[{index}]")


def parse_json(text):
    """Load a JSON value while rejecting non-standard constants and duplicate keys."""
    def reject_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON field: {key}")
            result[key] = value
        return result

    return json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_object)


def load_contract_examples():
    """Read every fenced JSON example and identify it by its Markdown heading."""
    document = CONTRACT_PATH.read_text(encoding="utf-8")
    pattern = r"^##+ (?P<heading>[^\n]+)$|^```json[ \t]*\n(?P<example>.*?)^```[ \t]*$"
    heading = ""
    for block in re.finditer(pattern, document, flags=re.MULTILINE | re.DOTALL):
        if block["heading"] is not None:
            heading = block["heading"]
            continue
        topic = re.match(r"4\.\d+ `(/[^`]+)`", heading)
        if topic:
            name = topic[1]
        elif ZONES_PATH.name in heading:
            name = ZONES_PATH.name
        else:
            raise ValueError(f"Unrecognized JSON example under heading {heading!r}")
        yield name, parse_json(block["example"])


def self_test():
    examples = set()
    count = 0
    for name, payload in load_contract_examples():
        if name == ZONES_PATH.name:
            validate_zones(payload)
        else:
            validate(name, payload)
        examples.add(name)
        count += 1
        print(f"OK {name}")
    missing = (TOPIC_FIELDS.keys() | {ZONES_PATH.name}) - examples
    require(not missing, f"Missing contract examples: {', '.join(sorted(missing))}")
    validate_zones(parse_json(ZONES_PATH.read_text(encoding="utf-8")))
    print(f"OK {count} CONTRACT.md JSON examples ({len(TOPIC_FIELDS)} topics), plus {ZONES_PATH.name} on disk")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--self-test", action="store_true", help="validate every CONTRACT.md JSON example and zones.json")
    mode.add_argument("--topic", choices=TOPIC_FIELDS, help="validate a custom topic payload")
    parser.add_argument("file", nargs="?", type=Path, help="UTF-8 JSON file (default: read UTF-8 JSON from stdin)")
    args = parser.parse_args()
    if args.self_test and args.file is not None:
        parser.error("--self-test does not take a file")
    try:
        if args.self_test:
            self_test()
        else:
            data = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.buffer.read().decode("utf-8")
            validate(args.topic, parse_json(data))
            print(f"OK {args.topic}")
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
