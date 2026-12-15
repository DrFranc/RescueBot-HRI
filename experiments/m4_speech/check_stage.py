"""Run from any directory. Keep the original stdout, stderr and exit code for each check."""
from datetime import datetime
import os
import re
from pathlib import Path
import subprocess
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "selfcheck"
STAGE = sys.argv[1] if len(sys.argv) > 1 else "manual"
if not STAGE.replace("_","").isalnum():
    raise SystemExit("use an alphanumeric stage name")
OUT.mkdir(exist_ok=True)
log = OUT / f"{datetime.now():%Y%m%d_%H%M%S}_{STAGE}.txt"
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
commands = [
    "interfaces/validate_contract.py --self-test",
    "interfaces/mock_publisher.py --topic /hri/victim_audio_req --dry-run",
    "interfaces/mock_publisher.py --topic /hri/tts_text --dry-run",
    " -m unittest discover -s host_app/m4_speech -p test_*.py -v",
    " -m unittest discover -s experiments/m4_speech -p test_*.py -v",
    " -m unittest discover -s ros2_ws/src/m6_arbitrator/test -v",
    " -m unittest discover -s experiments/m5_brain -v",
    "experiments/m4_speech/harness/scenarios.py",
    "experiments/m4_speech/preflight.py",
    "experiments/m4_speech/harness/check_victims.py",
    "rehearse_offline.ps1",
    "rehearse_live.ps1 -DryRun",
    "git status", "git diff --name-only origin/main...HEAD",
]
failed = 0
with log.open("x", encoding="utf-8") as dst:
    def emit(s):
        s = re.sub(r"(?i)[a-z]:[\\/]+Users[\\/]+[^\\/\r\n]+", "%USERPROFILE%", s)
        s = "\n".join(line.rstrip() for line in s.split("\n"))
        print(s, file=dst, flush=True)
        print(s, flush=True)
    emit(f"stage={STAGE} interpreter={sys.executable} HEAD=" +
         subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    for cmd in commands:
        args = cmd.split()
        if args[0] in ("rehearse_offline.ps1", "rehearse_live.ps1"):
            args = [shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-File",
                    str(Path(__file__).resolve().parent / args[0]), "-Python", sys.executable, *args[1:]]
        elif args[0] != "git":
            args = [sys.executable, "-B", "-X", "utf8"] + args
        emit("\n$ " + subprocess.list2cmdline(args))
        proc = subprocess.run(args, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
        emit(proc.stdout.rstrip())
        emit(f"exit={proc.returncode}")
        failed += proc.returncode != 0
    emit(f"\nfailures={failed} log={log.name}")
sys.exit(bool(failed))
