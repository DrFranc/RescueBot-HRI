"""Small rosbridge adapter. Never advertises motion, host_bridge or task topics."""
import asyncio
import json
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from m4_core import ASR, TTS, REQUEST, HEARTBEAT, packet, validate

ROS_TYPE = "std_msgs/msg/String"


def encode(topic, msg):
    validate(topic, msg)
    data = json.dumps(msg, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return json.dumps(dict(op="publish", topic=topic, msg={"data": data}), ensure_ascii=False)


async def heartbeat(send):
    seq = 0
    while True:
        await send(HEARTBEAT, packet(HEARTBEAT, client_id="m4_speech", seq=seq))
        seq += 1
        await asyncio.sleep(.2)


async def serve(url, app, enable_heartbeat, mic):
    delay = 1
    while True:
        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            await _session(url, app, enable_heartbeat, mic)
        except* (OSError, WebSocketException, EOFError) as exc:
            app.log("bridge_error", error=repr(exc))
        finally:
            # Never replay queued audio or an in-flight result after reconnect.
            await app.close()
        if loop.time() - started >= 10:
            delay = 1
        app.log("bridge_reconnect", delay_s=delay)
        await asyncio.sleep(delay)
        delay = min(8, 2*delay)


async def _session(url, app, enable_heartbeat, mic):
    async with connect(url, proxy=None, compression=None, open_timeout=5) as ws:
        async def send(topic, data):
            await ws.send(encode(topic, data))
        app.send = send
        for topic in [ASR] + ([HEARTBEAT] if enable_heartbeat else []):
            await ws.send(json.dumps(dict(op="advertise", topic=topic, type=ROS_TYPE)))
        for topic in (TTS, REQUEST):
            await ws.send(json.dumps(dict(op="subscribe", topic=topic, type=ROS_TYPE)))
        app.log("bridge_ready")
        async with asyncio.TaskGroup() as group:
            workers = [group.create_task(mic())] if mic else []
            if enable_heartbeat:
                workers.append(group.create_task(heartbeat(send)))
            try:
                async for data in ws:
                    try:
                        frame = json.loads(data)
                        if frame.get("op") == "publish" and frame.get("topic") in (TTS, REQUEST):
                            app.receive(frame["topic"], json.loads(frame["msg"]["data"]))
                    except (ValueError, KeyError, TypeError, AttributeError) as exc:
                        app.log("invalid_inbound", error=str(exc))
            finally:
                for worker in workers:
                    worker.cancel()
