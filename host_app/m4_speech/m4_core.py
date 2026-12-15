"""Single event-loop owner. No audio, networking or model dependencies."""
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from interfaces.validate_contract import validate

ASR = "/hri/asr_text"
TTS = "/hri/tts_text"
REQUEST = "/hri/victim_audio_req"
HEARTBEAT = "/system/heartbeat"


def millis():
    return time.time_ns() // 1_000_000


def packet(topic, **fields):
    msg = dict(schema_version="1.0", ts_ms=millis(), **fields)
    validate(topic, msg)
    return msg


@dataclass
class Recognition:
    segments: list[str] = field(default_factory=list)
    confidence: float = 0.
    snr_db: float | None = None
    status: str = "timeout_no_response"
    source: str = "unavailable"

    def payload(self, session_id, target_id=None, barge=False):
        text = "".join(self.segments).strip()
        status = self.status if text or self.status != "ok" else "low_snr_rejected"
        return packet(ASR, session_id=session_id, target_id=target_id,
                      source_role="commander" if target_id is None else "victim_sim",
                      is_final=True, is_barge_in=barge and target_id is None,
                      audio_status=status, text=text if status == "ok" else "",
                      confidence=self.confidence, snr_db=self.snr_db)


@dataclass(eq=False)
class Inquiry:
    sid: str
    target: str
    start: int
    timeout: int
    deadline: int

    def remaining(self, now):
        return max(0., (self.deadline - now) / 1e6)


class Core:
    def __init__(self, log=lambda *a, **kw: None, clock=time.perf_counter_ns):
        self.log, self.clock = log, clock
        self.active = None
        self.seen = set()
        self.latest = {}
        self.newest_ms = -1
        self.pending = deque()
        self.generation = 0

    def begin(self, req):
        validate(REQUEST, req)
        pair = req["session_id"], req["target_id"]
        stamp = req["ts_ms"]
        key = (*pair, stamp)
        duration = req["timeout_ms"]
        if not all(pair) or duration <= 0:
            raise ValueError("empty ID or non-positive timeout")
        # A single M6 sender owns the request order across targets.
        if (key in self.seen or stamp < self.newest_ms
                or (self.active and stamp <= self.newest_ms)
                or stamp <= self.latest.get(pair, -1)):
            self.log("duplicate_or_busy", session_id=pair[0], target_id=pair[1], ts_ms=stamp)
            return None
        if self.active:
            self.log("superseded", session_id=pair[0], target_id=pair[1],
                     old_session_id=self.active.sid, old_target_id=self.active.target,
                     old_ts_ms=self.newest_ms, ts_ms=stamp)
        self.newest_ms = stamp
        self.seen.add(key)
        self.latest[pair] = stamp
        start = self.clock()
        deadline = start + min(duration + 5000 - 2000, 11000) * 1_000_000
        self.active = Inquiry(*pair, start, duration, deadline)
        self.log("request", session_id=key[0], target_id=key[1], ts_ms=stamp, request_ns=start, deadline_ns=deadline)
        return self.active

    def wait_budget(self, q):
        if self.active is not q:
            return 0.
        now = self.clock()
        budget = min(q.timeout, q.remaining(now))
        q.deadline = min(q.deadline, now + int(budget*1e6))
        self.log("wait_budget", session_id=q.sid, ms=budget, shortened=budget < q.timeout)
        return budget

    def finish(self, q, result):
        if self.active is not q or q is None:
            return None
        now = self.clock()
        if now >= q.deadline:
            result = Recognition()
        response = result.payload(q.sid, q.target)
        self.active = None
        self.log("final_ready", session_id=q.sid, elapsed_ms=(now-q.start)/1e6,
                 confidence_source=result.source, status=response["audio_status"])
        return response

    def clear(self):
        self.generation += 1
        self.pending.clear()

    def enqueue(self, msg):
        validate(TTS, msg)
        estop = msg["priority"] == "estop"
        stop = estop or msg["interrupt_current"] or msg["cancel_only"]
        if stop:
            self.clear()
        if estop and self.active:
            self.log("abort_inquiry", session_id=self.active.sid)
            self.active = None
        if not msg["cancel_only"]:
            self.pending.append(msg)
        return stop

    def commander(self, result, barge=False):
        return result.payload("cmd-" + uuid.uuid4().hex, barge=barge)
