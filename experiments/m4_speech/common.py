"""Shared paths and guardrails for M4 data collection. No synthetic recordings."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import statistics

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for path in (ROOT, ROOT/"host_app"/"m4_speech", ROOT/"host_app"/"m5_brain",
             ROOT/"ros2_ws"/"src"/"m6_arbitrator"):
    sys.path.insert(0, str(path))
from config import ASSETS
from trace_log import Trace

SCRIPTS = HERE/"scripts"
REC = ASSETS/"m4_recordings"
NOISE = ASSETS/"m4_noise"
WORK = ASSETS/"m4_experiments"
# Approved 2026-12-15: no conversation recording or proxy speech noise.
NOISES = ("machine", "wind")
SEED = 4213144


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def lines(name):
    with (SCRIPTS/name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def require_assets():
    if not any(REC.glob("*.wav")) or not any(NOISE.glob("*.wav")):
        raise SystemExit("缺真实录音或噪声。请先看 experiments/m4_speech/README.md。未运行实验。")


def required(paths):
    missing = [p.name for p in paths if not p.is_file()]
    if missing:
        raise SystemExit(f"缺少 {len(missing)} 项，前 5 项为 {missing[:5]}")


def read_rows(path, event):
    with Path(path).open(encoding="utf-8") as f:
        return [row for row in map(json.loads, f) if row["event"] == event]


def describe(values):
    seq = sorted(values)
    if not seq:
        return {"n": 0}
    data = dict(n=len(seq), p50=statistics.median(seq), maximum=max(seq))
    if len(seq) >= 40:
        import numpy as np
        data["p95"] = float(np.quantile(seq, .95))
    return data
