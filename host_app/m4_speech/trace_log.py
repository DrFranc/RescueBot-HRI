"""JSONL event timestamps are local perf_counter_ns, never ROS simulation time."""
from pathlib import Path
import json
import subprocess
import threading
import time
import uuid


class Trace:
    def __init__(self, directory, device, params, prefix="m4"):
        root = Path(__file__).resolve().parents[2]
        git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
        rid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        self.meta = dict(run_id=rid, commit=git.stdout.strip() or "unversioned",
                         device=device, params=params)
        self.path = Path(directory) / f"{prefix}-{rid}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    def __call__(self, event, **values):
        row = dict(self.meta, event=event, mono_ns=time.perf_counter_ns(), **values)
        with self.lock, self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False) + "\n")
