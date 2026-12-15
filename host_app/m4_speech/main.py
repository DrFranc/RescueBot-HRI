"""Run M4 in one of two modes: no-network replay or local rosbridge."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import time

from m4_core import ASR, TTS, REQUEST, Core, Recognition, validate
from config import ASSETS
from trace_log import Trace
from audio_io import Output, load_wav, microphone, victim_file
from asr_engine import Engine, CommandStream
from bridge import serve
from interfaces.mock_publisher import make_messages
from interfaces.validate_contract import parse_json


async def console(topic, msg):
    validate(topic, msg)
    print(json.dumps({"topic": topic, "payload": msg}, ensure_ascii=False, allow_nan=False), flush=True)


class App:
    """All Core mutations run on the asyncio thread. Blocking audio runs in worker threads."""
    def __init__(self, engine, output, log, denoise=True, send=console):
        self.engine, self.output, self.log, self.send = engine, output, log, send
        self.core = Core(log)
        self.denoise = denoise
        self.wake = asyncio.Event()
        self.busy = False
        self.inquiry = None

    def barge(self):
        self.log("interrupt", reason="commander")
        self.core.clear()
        if self.core.active is None:
            self.output.cancel()
        else:
            self.log("inquiry_preserved", session_id=self.core.active.sid)

    async def commander(self, rec, barge):
        await self.publish(self.core.commander(rec, barge))

    async def publish(self, msg, q=None):
        validate(ASR, msg)
        await self.send(ASR, msg)
        elapsed = None if q is None else (time.perf_counter_ns()-q.start)/1e6
        self.log("final_published", payload=msg, elapsed_ms=elapsed, published_ms=time.time_ns()//1_000_000)
        if elapsed is not None and elapsed > 11000:
            self.log("budget_overrun", session_id=q.sid, elapsed_ms=elapsed)

    def receive(self, topic, msg):
        validate(topic, msg)
        if topic == TTS:
            self.log("tts_received", session_id=msg["session_id"], priority=msg["priority"])
            if self.core.enqueue(msg):
                self.log("interrupt", reason=msg["priority"], cancel_only=msg["cancel_only"])
                self.output.cancel()
            if msg["priority"] == "estop" and self.inquiry:
                self.inquiry.cancel()
            self.wake.set()
        elif topic == REQUEST:
            victim_file(msg["target_id"])  # validate the ID before touching the filesystem
            previous = self.core.active
            q = self.core.begin(msg)
            if q:
                if previous is not None and self.inquiry:
                    self.inquiry.cancel()
                self.output.cancel()
                self.output.ptt_owner = q
                self.inquiry = asyncio.create_task(self.answer(q, msg))
                self.inquiry.add_done_callback(lambda task: self.output.end_inquiry(q))
                self.inquiry.add_done_callback(self.check_inquiry)
        else:
            raise ValueError(f"unexpected input topic {topic}")

    def check_inquiry(self, task):
        if not task.cancelled() and task.exception():
            self.log("inquiry_error", error=repr(task.exception()))
        self.wake.set()

    async def speaker(self):
        while True:
            await self.wake.wait()
            self.wake.clear()
            while self.core.pending and not self.core.active:
                msg = self.core.pending.popleft()
                self.busy = True
                try:
                    await self.output.play(msg["text"], msg["session_id"])
                except Exception as exc:
                    self.log("audio_error", session_id=msg["session_id"], error=repr(exc))
                finally:
                    self.busy = False

    async def answer(self, q, request):
        try:
            await self._answer(q, request)
        except asyncio.CancelledError:
            self.log("inquiry_cancelled", session_id=q.sid)
            raise
        except Exception as exc:
            if self.core.active is q:
                self.output.cancel()
            self.log("audio_error", session_id=q.sid, error=repr(exc))
        finally:
            if self.core.active is q:
                self.core.active = None

    async def _answer(self, q, request):
        label = q.sid
        result = Recognition()
        try:
            # Keep a small scheduling margin for validation and publishing.
            remaining = lambda: max(0, (q.remaining(time.perf_counter_ns())-100)/1000)
            self.log("inquiry_start", session_id=label)
            async with asyncio.timeout(remaining()) as timer:
                played = await self.output.play(request["inquiry_text"], label, inquiry=True)
            self.log("inquiry_end", session_id=label, completed=played)
            if self.core.active is not q:
                return
            self.core.wait_budget(q)
            if played:
                async def reply():
                    path = victim_file(q.target)
                    self.log("read_recording", target=q.target, path=str(path))
                    if not path.is_file():
                        self.log("missing_audio", target=q.target)
                        return Recognition()
                    x = await asyncio.to_thread(load_wav, path)
                    self.log("recording_ready", samples=len(x))
                    # File PCM is fed directly into ASR. The microphone is never its source.
                    played, rec = await asyncio.gather(self.output.play(x, label+"/response"),
                                                       asyncio.to_thread(self.engine.file, x, self.denoise, 800))
                    return rec if played else Recognition()
                async with asyncio.timeout(remaining()) as timer:
                    result = await reply()
        except TimeoutError:
            if not timer.expired():
                raise  # device timeout, not a missing answer
            if self.core.active is not q:
                return
            self.output.cancel()
            self.log("budget_timeout", session_id=label)
        packet = self.core.finish(q, result)
        if packet is not None:
            await self.publish(packet, q)

    async def drain(self):
        while self.busy or self.core.pending or self.core.active or (self.inquiry and not self.inquiry.done()):
            await asyncio.sleep(.01)
        if self.inquiry and not self.inquiry.cancelled():
            await self.inquiry

    async def close(self):
        self.core.clear()
        self.core.active = None
        self.output.cancel()
        if self.inquiry and not self.inquiry.done():
            self.inquiry.cancel()
            await asyncio.gather(self.inquiry, return_exceptions=True)


def inputs(path):
    if not path:
        return [(0, t, m) for t, m in make_messages([TTS, REQUEST])]
    raw = sys.stdin.read() if str(path) == "-" else Path(path).read_text(encoding="utf-8-sig")
    if raw.strip().startswith("OK "):
        return [(0, t, parse_json(p)) for _, t, p in (line.split(" ", 2) for line in raw.splitlines() if line)]
    data = parse_json(raw)
    rows = []
    for item in data if isinstance(data, list) else [data]:
        payload = item.get("payload", item)
        topic = item.get("topic", REQUEST if "inquiry_text" in payload else TTS)
        validate(topic, payload)
        rows.append((item.get("delay_ms", 0), topic, payload))
    return rows


async def run(a, *, prepared_engine=None, send=console):
    log = Trace(a.log_dir, a.device, vars(a))
    print("JSONL:", log.path, file=sys.stderr)
    fixtures = inputs(a.input) if a.dry_run else []
    need = a.bridge or any(t == REQUEST and victim_file(p["target_id"]).is_file() for _, t, p in fixtures)
    engine = prepared_engine if prepared_engine is not None else (Engine(a.device, log) if need else None)
    if prepared_engine is not None:
        engine.log = log
    output = Output(log, a.tts_mode, a.dry_run and not a.play, a.output_device)
    samples = await output.prewarm()
    if prepared_engine is not None and a.bridge and not samples:
        raise RuntimeError("Inquiry prewarm failed")
    app = App(engine, output, log, not a.no_denoise, send=send)
    async with asyncio.TaskGroup() as group:
        speaker = group.create_task(app.speaker())
        try:
            if a.dry_run:
                for delay, topic, data in fixtures:
                    if delay:
                        await asyncio.sleep(delay / 1000)
                    app.receive(topic, data)
                    if not a.timed:
                        await app.drain()
                await app.drain()
            else:
                def mic():
                    stream = CommandStream(engine, a.vad_end_ms, not a.no_denoise)
                    return microphone(stream, output, a.duplex, app.commander,
                                      app.barge, log, a.input_device)
                await serve(a.url, app, a.heartbeat, None if a.no_mic else mic)
        finally:
            speaker.cancel()
            await app.close()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--bridge", action="store_true")
    p.add_argument("--url", default="ws://127.0.0.1:9090")
    p.add_argument("--input", help="JSON file or - for stdin; default is mock_publisher")
    p.add_argument("--play", action="store_true", help="Enable loudspeaker in dry-run")
    p.add_argument("--timed", action="store_true", help="Use fixture delays instead of waiting between messages")
    p.add_argument("--heartbeat", action="store_true")
    p.add_argument("--no-mic", action="store_true")
    p.add_argument("--input-device", type=int)
    p.add_argument("--output-device", type=int)
    p.add_argument("--device", choices=("cpu", "cuda:0"), default="cpu")
    p.add_argument("--no-denoise", action="store_true")
    p.add_argument("--duplex", choices=("half", "full", "ptt"), default="half")
    p.add_argument("--vad-end-ms", type=int, default=800)
    p.add_argument("--tts-mode", choices=("whole", "split"), default="split")
    p.add_argument("--log-dir", type=Path, default=ASSETS / "m4_logs")
    args = p.parse_args(argv)
    if args.vad_end_ms < 200 or args.vad_end_ms > 3000:
        p.error("--vad-end-ms must be between 200 and 3000")
    return args


if __name__ == "__main__":
    try:
        asyncio.run(run(parse_args()))
    except KeyboardInterrupt:
        pass
