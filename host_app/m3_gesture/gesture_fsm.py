import math
import uuid


class GestureFSM:
    LABELS = {"Open_Palm", "Closed_Fist", "Thumb_Up", "Victory", "Thumb_Down"}

    def __init__(self, high=0.75, low=0.50, hold_ms=400,
                 estop_ms=120, cooldown_ms=300):
        if not 0 <= low < high <= 1:
            raise ValueError("Require 0 <= low < high <= 1")
        if min(hold_ms, estop_ms, cooldown_ms) <= 0:
            raise ValueError("Durations must be positive")
        self.high, self.low = high, low
        # User-approved development calibration; requires fresh validation.
        self.entry_thresholds = {"Open_Palm": 0.63, "Thumb_Down": 0.68, "Thumb_Up": 0.63}
        if any(not low < value <= 1 for value in self.entry_thresholds.values()):
            raise ValueError("Gesture entry thresholds must exceed low")
        self.hold_ms, self.estop_ms = hold_ms, estop_ms
        self.cooldown_ms = cooldown_ms
        self.state = "IDLE"
        self.label = None
        self.started = None
        self.release_started = None
        self.last_ms = None

    def update(self, label, confidence, now_ms, ts_ms):
        # now_ms: monotonic milliseconds; ts_ms: UTC epoch milliseconds.
        if not math.isfinite(now_ms):
            raise ValueError("Invalid monotonic time")
        if self.last_ms is not None and now_ms < self.last_ms:
            raise ValueError("Monotonic time moved backwards")
        self.last_ms = now_ms
        valid = (label in self.LABELS
                 and math.isfinite(confidence)
                 and 0 <= confidence <= 1)

        entry_high = self.entry_thresholds.get(label, self.high)
        if self.state == "ACTIVE":
            # A different gesture must not block the short ESTOP path.
            if label == "Open_Palm" and self.label != label and valid and confidence >= entry_high:
                self.state = "CANDIDATE"
                self.label, self.started = label, now_ms
                self.release_started = None
                return None
            if valid and label == self.label and confidence >= self.low:
                self.release_started = None
            else:
                if self.release_started is None:
                    self.release_started = now_ms
                if now_ms - self.release_started >= self.cooldown_ms:
                    self.state = "IDLE"
                    self.label = None
                    self.release_started = None
            return None

        if not valid or confidence < entry_high:
            self.state, self.label, self.started = "IDLE", None, None
            return None

        if self.state == "IDLE" or label != self.label:
            self.state = "CANDIDATE"
            self.label, self.started = label, now_ms
            return None

        held = now_ms - self.started
        required = self.estop_ms if label == "Open_Palm" else self.hold_ms
        if held < required:
            return None

        self.state = "ACTIVE"
        return {
            "schema_version": "1.0",
            "event_id": str(uuid.uuid4()),
            "gesture": label,
            "confidence": float(confidence),
            "fsm_state": "ACTIVE",
            "hold_ms": int(held),
            "ts_ms": int(ts_ms),
        }
