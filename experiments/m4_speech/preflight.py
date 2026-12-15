"""Read-only checks for unmodified victim WAVs. No audio devices."""
import asyncio
import math
import numpy as np
import soundfile as sf
from common import ASSETS, Trace, sha
from audio_io import Output, load_wav
from asr_engine import Engine, noise_reduce
from config import SAMPLE_RATE as SR, VICTIM


def outside_ms(x, intervals):
    voice = np.zeros(len(x), dtype=bool)
    for a, b in intervals:
        if b > a >= 0:
            voice[int(a*SR/1000):int(b*SR/1000)] = True
    return int((~voice).sum())*1000/SR


def inspect(path, engine, prompt_ms):
    info = sf.info(path)
    x = load_wav(path)
    spans = engine.detect(noise_reduce(x), 800)
    outside = outside_ms(x, spans)
    estimate = prompt_ms + info.duration*1000 + 800
    peak = float(np.abs(x).max())
    reasons = []
    if (info.samplerate, info.channels, info.subtype) != (SR, 1, "PCM_16"):
        reasons.append("format")
    if estimate > 11000:
        reasons.append("budget")
    if outside < 300:
        reasons.append("background")
    if not spans or outside == len(x)*1000/SR:
        reasons.append("no_voice")
    return dict(name=path.name, sha256=sha(path), rate=info.samplerate, channels=info.channels,
                subtype=info.subtype, duration_s=info.duration, peak_dbfs=round(20*math.log10(max(peak,1e-12)),2),
                intervals_ms=spans, outside_ms=outside, prompt_ms=prompt_ms, projected_ms=estimate,
                result="FAIL" if reasons else "PASS", reasons=reasons)


def run(engine, log, prompt_ms):
    if not prompt_ms:
        raise RuntimeError("Missing SAPI warmup")
    files = sorted(VICTIM.glob("V*.wav"))
    if not files:
        print("FAIL no WAVs", VICTIM)
        return False
    ok = True
    for path in files:
        try:
            row = inspect(path, engine, prompt_ms)
        except Exception as exc:
            row = dict(name=path.name, result="FAIL", error=repr(exc))
        log("preflight", **row)
        print(row, flush=True)
        ok &= row["result"] == "PASS"
    return ok


if __name__ == "__main__":
    log = Trace(ASSETS/"m4_logs", "cpu", {"speaker": False, "mic": False}, "preflight")
    print(log.path)
    samples = asyncio.run(Output(log).prewarm())
    raise SystemExit(0 if run(Engine("cpu", log), log, samples*1000/SR) else 1)
