"""Run with --cli-text for offline input or --bridge for rosbridge traffic."""
import argparse
import asyncio
import json

from brain import Brain, contract, now_ms


def encode(topic: str, payload: dict) -> str:
    contract.validate(topic, payload)
    return json.dumps({"op": "publish", "topic": topic,
                       "msg": {"data": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))}},
                      ensure_ascii=False)


def tts(packet: dict) -> dict:
    return {"schema_version": "1.0", "session_id": packet["trace_id"],
            "target_role": "commander", "text": packet["reply_text"],
            "priority": "normal", "interrupt_current": False,
            "cancel_only": False, "ts_ms": now_ms()}


def cli(brain: Brain) -> None:
    print("M5 CLI: enter commander text or an /hri/asr_text JSON object. Ctrl+C to exit.")
    while True:
        try:
            line = input("M5> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        try:
            payload = json.loads(line) if line.startswith("{") else None
            if isinstance(payload, dict) and payload.get("kind") == "inquiry":
                brain.register_inquiry(payload["session_id"], payload["target_id"])
                print("inquiry registered")
                continue
            result = brain.handle_asr(payload) if payload is not None else brain.command(line)
            print(json.dumps(result, ensure_ascii=False, indent=2) if result else "ignored: non-final or stale input")
        except (ValueError, KeyError, TypeError) as error:
            print(f"input error: {error}")


async def bridge(brain: Brain, url: str) -> None:
    try:
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException
    except ImportError as error:
        raise SystemExit("Install websockets in a Windows Python environment to use --bridge") from error
    while True:
        try:
            async with connect(url, open_timeout=5, proxy=None, compression=None) as ws:
                for topic in ("/hri/asr_text", "/hri/victim_audio_req", "/hazard/detections", "/system/state"):
                    await ws.send(json.dumps({"op": "subscribe", "topic": topic, "type": "std_msgs/msg/String"}))
                for topic in ("/hri/task_cmd", "/hri/tts_text"):
                    await ws.send(json.dumps({"op": "advertise", "topic": topic, "type": "std_msgs/msg/String"}))
                async for raw in ws:
                    try:
                        frame = json.loads(raw)
                        if not isinstance(frame, dict):
                            continue
                        if frame.get("op") != "publish":
                            continue
                        topic = frame.get("topic")
                        payload = json.loads(frame["msg"]["data"])
                        if not isinstance(payload, dict):
                            continue
                        if topic == "/hri/victim_audio_req":
                            contract.validate(topic, payload)
                            brain.register_inquiry(payload["session_id"], payload["target_id"])
                        elif topic == "/hri/asr_text":
                            result = await asyncio.to_thread(brain.handle_asr, payload)
                            if result is not None:
                                await ws.send(encode("/hri/task_cmd", result))
                                await ws.send(encode("/hri/tts_text", tts(result)))
                        elif topic == "/hazard/detections":
                            brain.handle_detection(payload)
                        elif topic == "/system/state":
                            brain.handle_system_state(payload)
                    except (ValueError, KeyError, TypeError) as error:
                        print(f"Ignored invalid incoming message: {error}")
        except (OSError, TimeoutError, WebSocketException) as error:
            print(f"Bridge disconnected: {error}; retrying")
            await asyncio.sleep(2)


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cli-text", action="store_true")
    mode.add_argument("--bridge", action="store_true")
    parser.add_argument("--url", default="ws://127.0.0.1:9090")
    args = parser.parse_args()
    brain = Brain()
    if args.cli_text:
        cli(brain)
    else:
        asyncio.run(bridge(brain, args.url))


if __name__ == "__main__":
    main()
