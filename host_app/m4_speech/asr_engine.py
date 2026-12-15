"""One serialized model pair. VAD caches are private to each stream."""
import contextlib
import math
import re
import sys
import threading
import time

import numpy as np
from scipy import signal
from config import ASR_MODEL, VAD_MODEL, LOW_SNR_DB, SNR_SCALE_DB, SAMPLE_RATE as SR
from m4_core import Recognition


def noise_reduce(x):
    """Fixed spectral subtraction with a per-frequency low-energy noise estimate."""
    if len(x) < 512:
        return x
    _, _, z = signal.stft(x, fs=SR, nperseg=512, noverlap=384)
    power = abs(z)**2
    floor = np.quantile(power, .2, axis=1, keepdims=True)
    gain = np.sqrt(np.maximum(.08, 1 - floor / (power + 1e-12)))
    y = signal.istft(z*gain, fs=SR, nperseg=512, noverlap=384)[1]
    return y[:len(x)].astype("float32")


def estimate_snr(x, intervals):
    mask = np.zeros(len(x), dtype=bool)
    for a, b in intervals:
        mask[max(a, 0):max(0, b)] = True
    if mask.sum() < 160 or (~mask).sum() < 800:
        return None
    total = float(np.mean(x[mask].astype("float64")**2))
    noise = float(np.mean(x[~mask].astype("float64")**2))
    return round(10*math.log10(max(total-noise, 1e-12)/max(noise, 1e-12)), 3)


def confidence(snr):
    return 0. if snr is None else round(1/(1+math.exp((LOW_SNR_DB-snr)/SNR_SCALE_DB)), 5)


class Engine:
    def __init__(self, device="cpu", log=lambda *a, **kw: None):
        self.log, self.lock = log, threading.Lock()
        with contextlib.redirect_stdout(sys.stderr):
            import torch
            from funasr import AutoModel
            if device.startswith("cuda") and not torch.cuda.is_available():
                raise RuntimeError("CUDA unavailable. Specify --device cpu for a CPU run.")
            def load(folder):
                if not (folder / "model.pt").is_file():
                    raise FileNotFoundError(folder / "model.pt")
                return AutoModel(model=str(folder), trust_remote_code=False, device=device,
                                 disable_update=True, disable_pbar=True, ncpu=4)
            self.vad, self.recognizer = load(VAD_MODEL), load(ASR_MODEL)

    def detect(self, x, end_ms, cache=None):
        streaming = cache is not None
        self.log("vad_start", stream=streaming, samples=len(x))
        with self.lock:
            result = self.vad.generate(input=x, cache=cache if streaming else {},
                                       is_final=not streaming, is_streaming_input=streaming,
                                       chunk_size=100 if streaming else 60000,
                                       max_end_silence_time=end_ms, dynamic_silence=False)
        intervals = result[0]["value"] if result else []
        self.log("vad_end", intervals=intervals)
        return intervals

    def transcribe(self, raw, filtered, intervals):
        """Only VAD-positive sample ranges enter SenseVoice. Never take SNR from a manifest."""
        snr = estimate_snr(raw, intervals)
        tokens, scores = [], []
        for a, b in intervals:
            y = filtered[a:b]
            if len(y) < 400:
                continue
            with self.lock:
                out = self.recognizer.generate(input=y, language="zh", use_itn=True, cache={})
            if out:
                item = out[0]
                tokens.append(re.sub(r"<\|.*?\|>", "", item["text"]).strip())
                value = item.get("confidence")
                if isinstance(value, (float, int)) and 0 <= value <= 1:
                    scores.append(float(value))
        if not intervals:
            result = Recognition()
        else:
            native = bool(scores) and len(scores) == len(tokens)
            conf = min(scores) if native else confidence(snr)
            ok = snr is not None and snr >= LOW_SNR_DB and bool("".join(tokens).strip())
            result = Recognition(tokens, conf, snr, "ok" if ok else "low_snr_rejected",
                                 "native" if native else "snr_proxy_v1")
        self.log("asr_done", raw_text="".join(tokens), confidence=result.confidence,
                 confidence_source=result.source, snr_db=snr, status=result.status,
                 vad_segments=len(intervals))
        return result

    def file(self, samples, denoise=True, end_ms=800):
        raw = np.ascontiguousarray(samples, dtype=np.float32)
        if len(raw) < 800:
            return Recognition()
        x = noise_reduce(raw) if denoise else raw
        intervals = [(max(0, int(a*16)), min(len(raw), int(b*16)))
                     for a, b in self.detect(x, end_ms) if b > a >= 0]
        return self.transcribe(raw, x, intervals)


class CommandStream:
    """100 ms microphone blocks. The bounded buffer preserves margins for noise estimation."""
    def __init__(self, engine, end_ms, denoise=True):
        self.engine, self.end_ms, self.denoise = engine, end_ms, denoise
        self.reset()

    def reset(self):
        self.cache, self.start = {}, None
        self.raw = np.empty(0, dtype=np.float32)
        self.offset = 0

    def push(self, block, on_start=None, valid_until=None):
        block = np.ascontiguousarray(block, dtype=np.float32)
        self.raw = np.concatenate((self.raw, block))
        results = []
        for a, b in self.engine.detect(block, self.end_ms, self.cache):
            if a >= 0:
                self.start = int(a*16)
                if on_start:
                    on_start()
            if b >= 0 and self.start is not None:
                lo = max(0, self.start-self.offset)
                hi = min(len(self.raw), int(b*16)-self.offset)
                if hi > lo:
                    left, right = max(0, lo-8000), min(len(self.raw), hi+8000)
                    if valid_until is not None:
                        right = min(right, max(left, valid_until-self.offset))
                        hi = min(hi, right)
                    if hi <= lo:
                        self.start = None
                        continue
                    raw = self.raw[left:right]
                    filtered = noise_reduce(raw) if self.denoise else raw
                    rec = self.engine.transcribe(raw, filtered, [(lo-left, hi-left)])
                    results.append((rec, time.perf_counter_ns(), b))
                self.start = None
        retain = 62*SR if self.start is not None else 2*SR
        if len(self.raw) > retain:
            self.offset += len(self.raw)-retain
            self.raw = self.raw[-retain:].copy()
        return results
