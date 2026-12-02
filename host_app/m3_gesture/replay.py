"""Replay JSONL recognition samples locally; never connects to rosbridge.

Each line requires:
{"gesture":"Closed_Fist","confidence":0.9,"elapsed_ms":0,"ts_ms":1800000000000}
elapsed_ms is monotonic time relative to recording start.
ts_ms is the original UTC epoch timestamp.
"""
import argparse
import json
import sys

from gesture_fsm import GestureFSM


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="UTF-8 JSONL recognition samples")
    args = parser.parse_args()
    fsm = GestureFSM()
    samples = events = 0

    with open(args.file, encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                sample = json.loads(line)
                elapsed = sample["elapsed_ms"]
                stamp = sample["ts_ms"]
                score = sample["confidence"]
                label = sample["gesture"]
                if not isinstance(label, str):
                    raise ValueError("gesture must be a string")
                if type(elapsed) not in (int, float) or elapsed < 0:
                    raise ValueError("elapsed_ms must be nonnegative")
                if type(stamp) is not int or stamp < 0:
                    raise ValueError("ts_ms must be a nonnegative integer")
                if type(score) not in (int, float) or not 0 <= score <= 1:
                    raise ValueError("confidence must be between 0 and 1")
                event = fsm.update(label, score, elapsed, stamp)
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"Invalid sample at line {line_number}: {exc}") from exc
            samples += 1
            if event is not None:
                print(json.dumps(event, ensure_ascii=False,
                                 separators=(",", ":"), allow_nan=False))
                events += 1

    if samples == 0:
        raise ValueError("No samples in input file")
    print(f"REPLAY_DONE samples={samples} events={events}", file=sys.stderr)


if __name__ == "__main__":
    main()
