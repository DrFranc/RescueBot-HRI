"""In-memory integration: real M4/M5/M6/ledger, mocked audio, clock and sensors."""
import math
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
for sub in ("", "host_app/m4_speech", "host_app/m5_brain", "host_app/m6_gui",
            "ros2_ws/src/m6_arbitrator"):
    sys.path.insert(0, str(ROOT / sub))
from m4_core import Core, Recognition, REQUEST, TTS, ASR
from trace_log import Trace
from brain import Brain
from bridge_client import DisasterLedger
from interfaces.validate_contract import validate, load_contract_examples
from m6_arbitrator.arbitrator_core import ArbitratorCore, ArbitratorConfig


class OfflineOnly:
    def choose(self, *_):
        raise AssertionError("victim audio must never invoke cloud tools")


class Bus:
    def __init__(self):
        self.ms = 0
        self.epoch = time.time_ns() // 1_000_000
        self.m4 = Core(clock=lambda: self.ms * 1_000_000)
        self.m5 = Brain(cloud=OfflineOnly())
        self.gui = DisasterLedger()
        self.history, self.reasons, self.finals = [], [], []
        self.restart_m6()

    def restart_m6(self):
        self.m6 = ArbitratorCore(config=ArbitratorConfig(zones_path=ROOT / "interfaces/zones.json"),
                                 monotonic_fn=lambda: 100 + self.ms / 1000,
                                 time_ms_fn=lambda: self.epoch + self.ms)
        self.m6.set_nav_action_available(True)
        self.observe()
        self.advance(0)
        self.advance(600)

    def observe(self, out=None):
        if not self.history or self.history[-1] != self.m6.state:
            self.history.append(self.m6.state)
        if out and out.rejected_reason:
            self.reasons.append(out.rejected_reason)
        for msg in out.messages if out else []:
            validate(msg.topic, msg.payload)
            if msg.topic == REQUEST:
                r = msg.payload
                self.m5.register_inquiry(r["session_id"], r["target_id"])
                self.q = self.m4.begin(r)
            elif msg.topic == TTS:
                self.m4.enqueue(msg.payload)

    def advance(self, delta_ms):
        # Simulate healthy heartbeats continuously, including long waits.
        while True:
            step = min(200, delta_ms)
            self.ms += step
            self.m6.on_scan([2.] * 360, 0., math.pi / 180)
            self.observe(self.m6.on_odom(0., 0.))
            self.m6.on_heartbeat(dict(client_id="host_bridge", seq=self.ms,
                                      ts_ms=self.epoch+self.ms, schema_version="1.0"))
            self.observe(self.m6.tick_watchdogs())
            delta_ms -= step
            if delta_ms <= 0:
                return

    def detect(self, target="V01"):
        msg = dict(load_contract_examples())["/hazard/detections"]
        msg.update(target_id=target, victim_audio_id=target, ts_ms=self.epoch+self.ms)
        validate("/hazard/detections", msg)
        self.observe(self.m6.on_detection(msg))
        assert self.m6.state == "INTERACTING"
        return self.q

    def deliver(self, final):
        validate(ASR, final)
        self.observe(self.m6.on_asr_text(final))
        with patch("brain.now_ms", return_value=self.epoch+self.ms):
            cmd = self.m5.handle_asr(final)
        assert cmd and cmd["action"] == "update_victim_record"
        validate("/hri/task_cmd", cmd)
        self.observe(self.m6.on_task_cmd(cmd))
        return self.gui.apply_task_cmd(cmd)


CASES = ("normal", "missing", "low_snr", "delayed_transport", "two_segments",
         "estop", "m6_restart", "new_target")


def scenario(case, prompt_ms=4500, audio_ms=1300):
    assert case in CASES
    bus = Bus()
    target = "V02" if case == "missing" else "V01"
    q = bus.detect(target)
    bus.advance(prompt_ms)
    budget = bus.m4.wait_budget(q)
    mock = Recognition(["我在里面"], .8, 12., "ok", "mock")
    if case == "estop":
        signal = bus.m4.commander(Recognition(["急停"], .8, 12., "ok", "mock"))
        bus.observe(bus.m6.on_asr_text(signal))
    if case == "low_snr":
        mock = Recognition(["听错"], .1, -2., "low_snr_rejected", "mock")
    if case == "missing":
        mock = Recognition()
    if case == "two_segments":
        mock.segments = ["我在里面，", "门打不开。"]
    bus.advance(min(int(budget), audio_ms) if case != "missing" else 0)
    if case in ("m6_restart","new_target"):
        # Same M6 ID, newer timestamp: only the replacement may finish.
        old = q
        bus.restart_m6()
        if case == "new_target":
            target = "V02"
        q = bus.detect(target)
        assert q and q.target == target and q is not old
        if case == "m6_restart":
            assert q.sid == old.sid
        assert bus.m4.finish(old, mock) is None
        bus.advance(prompt_ms)
        bus.m4.wait_budget(q)
        bus.advance(audio_ms)
    final = bus.m4.finish(q, mock)
    elapsed = (bus.ms*1_000_000-q.start)/1e6
    assert bus.m4.finish(q, mock) is None
    risk = None
    entry = None
    if case == "estop":
        assert final is None and bus.m6.state == "ESTOP"
    else:
        assert final and final["is_final"] and elapsed <= 11000
        bus.finals.append(final)
        if case == "delayed_transport":
            # Deliberate delay AFTER M4's final. Test upstream handling of stale messages.
            bus.advance(14000)
            assert bus.m6.state == "IDLE"
            risk = "GUI accepts valid late task even though M6 rejects it"
        elif case == "m6_restart":
            risk = "M4 supersedes unsent reply. Already published messages still share IDs."
        entry = bus.deliver(final)
        assert bus.m6.state == "IDLE"
        expected = "no_response" if case in ("low_snr", "missing") else "responded"
        assert entry.interaction_state == expected
        assert bus.m5.targets[target]["interaction_state"] == expected
        if case == "two_segments":
            assert entry.clues == ["我在里面，门打不开。"]
        if case in ("missing", "low_snr"):
            assert not entry.clues and final["text"] == ""
    assert bus.reasons == (["not_interacting"] if case == "delayed_transport" else [])
    return dict(case=case, mock=True, m6=bus.history, rejected_reason=bus.reasons,
                final_count=len(bus.finals), simulated_final_ms=elapsed if final else None,
                gui_state=entry.interaction_state if entry else None, risk=risk)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    tr = Trace(Path(__file__).resolve().parents[1]/"selfcheck", "mock",
               dict(prompt_ms=4500, audio_ms=1300), "offline")
    for name in CASES:
        result = scenario(name)
        tr("scenario", **result)
        print(result)
    print(tr.path)
