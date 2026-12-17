"""Real WAV + SAPI + ASR. Simulated sensors; silent PCM clock unless --real-device."""
import argparse
import asyncio
from contextlib import nullcontext
import json
import sounddevice as sd
import hashlib
from pathlib import Path
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness.scenarios import Bus
from asr_engine import Engine
from audio_io import Output, victim_file
from config import ASSETS
from host_app.m4_speech.main import App
from m4_core import ASR, REQUEST, validate
from trace_log import Trace


class OfflineBus(Bus):
    def observe(self, out=None):
        super().observe(out)
        for msg in out.messages if out else ():
            if msg.topic == REQUEST:
                self.request = msg.payload.copy()


class ClockSink:
    """Consume real PCM on its nominal clock. No PortAudio/driver timing is measured."""
    def __init__(self, samplerate, **kwargs):
        self.rate = samplerate
        self.samples = 0

    def start(self):
        self.started = time.perf_counter()

    def write(self, data):
        self.samples += len(data)
        time.sleep(max(0., self.started + self.samples/self.rate - time.perf_counter()))
        return False

    def stop(self):
        pass

    abort = close = stop


async def check(engine, log, target, *, real=False, device=None, trial=1, player=None, cold=False,
                expected="ok"):
    if real and expected != "ok":
        raise ValueError("R1 always requires a valid response")
    timing = {}
    def observe(event, **kw):
        if event == "final_published":
            timing["elapsed_ms"] = kw["elapsed_ms"]
        if event in ("budget_timeout", "budget_overrun", "audio_error"):
            timing[event] = True
        log(event, **kw)
    log("trial_start", target=target, trial=trial, cold=cold)
    bus = OfflineBus()
    bus.detect(target)
    req = bus.request
    messages, captured = [], []

    async def collect(topic, payload):
        validate(topic, payload)
        if topic != ASR:
            raise ValueError(topic)
        messages.append(payload)

    def sink(**kwargs):
        captured.append(ClockSink(**kwargs))
        return captured[-1]

    audio = victim_file(target)
    log("source", target=target, sha256=hashlib.sha256(audio.read_bytes()).hexdigest()
        if audio.is_file() else None)
    app = App(engine, player or Output(log, device=device), observe, send=collect)
    if player is None and not await app.output.prewarm():
        raise RuntimeError("No inquiry PCM")
    with nullcontext() if real else patch("audio_io.sd.OutputStream", side_effect=sink):
        t0 = time.perf_counter_ns()
        try:
            app.receive(REQUEST, req)
            await app.drain()
        finally:
            await app.close()
        elapsed = (time.perf_counter_ns()-t0)/1e6
    bus.advance(round(elapsed))
    if len(messages) != 1:
        log("trial_error", target=target, trial=trial, final_count=len(messages), **timing)
        raise RuntimeError(f"Expected one final, got {len(messages)}")
    final, = messages
    if (not final["is_final"] or final["session_id"] != req["session_id"]
            or final["target_id"] != target or final["is_barge_in"]
            or final["source_role"] != "victim_sim"):
        raise ValueError("Wrong final response or mismatched inquiry")
    entry = bus.deliver(final)
    result = dict(target=target, trial=trial, cold=cold, status=final["audio_status"],
                  final_count=len(messages), m6=bus.history, rejected=bus.reasons,
                  gui=entry.interaction_state, m5=bus.m5.targets[target]["interaction_state"],
                  **timing)
    if not real:
        result.update(pcm_seconds=[s.samples/s.rate for s in captured],
                      mock_sink_elapsed_ms=round(elapsed, 1))
    state = "responded" if expected=="ok" else "no_response"
    result["passed"] = bool(not bus.reasons and bus.m6.state == "IDLE" and
                            entry.interaction_state == result["m5"] == state and
                            result["status"] == expected and not timing.get("budget_timeout") and
                            (expected=="ok" or (not final["text"] and not entry.clues)) and
                            timing["elapsed_ms"] <= (10500 if real else 11000))
    log("real_result" if real else "offline_result", **result)
    print(result, flush=True)
    return result


def plan(real, trials=None):
    if trials is None:
        trials = 10 if real else 1
    if trials < 1 or (not real and trials != 1):
        raise ValueError("Invalid number of trials for selected mode")
    return [(i, target) for i in range(1, trials+1) for target in ("V01", "V02")]


async def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--real-device", action="store_true")
    p.add_argument("--output-device", type=int)
    p.add_argument("--trials",type=int,help="R1 repeats per target, default 10")
    args = p.parse_args()
    order = plan(args.real_device,args.trials)
    real = args.real_device
    info = sd.query_devices(args.output_device, "output") if real else None
    log = Trace(ASSETS/"m4_logs", "cpu",
                dict(real_audio=True, real_tts=True, denoise=True, mock_audio_sink=not real,
                     mock_sensors_clock=True, rosbridge=False, microphone=False, output=info),
                "R1" if real else "victim-check")
    print(log.path, flush=True)
    engine = Engine("cpu", log)
    player = Output(log, device=args.output_device)
    if not await player.prewarm():
        raise RuntimeError("No inquiry PCM")
    rows = []
    for trial,target in order:
        result = await check(engine, log, target, trial=trial, player=player,
                             real=real, cold=not rows)
        rows.append(result)
        if real:
            root = Path(__file__).resolve().parents[1]/"results"
            root.mkdir(exist_ok=True)
            report = dict(log=log.path.name, device=info["name"], index=info["index"],
                          commit=log.meta["commit"], rosbridge=False, mic=False,
                          cold_definition="First request in process after PCM warmup",
                          max_ms=max(r["elapsed_ms"] for r in rows),
                          passed=sum(r["passed"] for r in rows), trials=rows)
            (root/f"{log.path.stem}.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
        if not result["passed"]:
            raise SystemExit("STOP: check trial status, time budget or ledger. See "+str(log.path))

if __name__ == "__main__":
    asyncio.run(run())
