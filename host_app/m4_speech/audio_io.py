"""Low latency PCM output and microphone input. No audio files are written."""
import asyncio
import ctypes
import math
import queue
import re
import threading
import time
import numpy as np
import sounddevice as sd
import soundfile as sf
from scipy.signal import resample_poly
from config import SAMPLE_RATE as SR, TAIL_MS, VICTIM
from tts_engine import INQUIRY, pieces, synthesize


def load_wav(path):
    x, rate = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if not len(x) or not np.isfinite(x).all():
        raise ValueError("empty or invalid recording")
    if rate != SR:
        g = math.gcd(SR, rate)
        x = resample_poly(x, SR//g, rate//g).astype("float32")
    return x


def victim_file(target):
    if not re.fullmatch(r"V[0-9]{2,6}", target):
        raise ValueError("invalid victim audio ID")
    return VICTIM / (target + ".wav")


class Output:
    def __init__(self, log, mode="split", silent=False, device=None):
        self.log, self.mode, self.silent, self.device = log, mode, silent, device
        self.token = threading.Event()
        self.lock = threading.Lock()
        self.playing = False
        self.closed_until = 0
        self.ptt_owner = None
        self.rendering_sid = None
        self.ptt_tail = (0, None)
        self.cache = {}
        self.device_settings = {}
        if device is not None:
            api = sd.query_hostapis(sd.query_devices(device, "output")["hostapi"])
            if "WASAPI" in api["name"]:
                # Shared Windows mixer converts 16 kHz PCM to the device mix rate.
                self.device_settings["extra_settings"] = sd.WasapiSettings(auto_convert=True)

    def _render(self, text, inquiry, label):
        key = (text, 4 if inquiry else 2, inquiry)
        if inquiry and key in self.cache:
            self.log("cache_hit", label=label, samples=len(self.cache[key]))
            return self.cache[key]
        if inquiry:
            self.log("cache_miss", label=label)
        pcm = synthesize(text, inquiry=inquiry, log=self.log, label=label)
        if inquiry and len(self.cache) < 32:
            self.cache[key] = pcm
        return pcm

    async def prewarm(self):
        if self.silent:
            return 0
        def render():
            with self.lock:
                return sum(len(self._render(x, True, "warmup")) for x in pieces(INQUIRY, self.mode))
        try:
            return await asyncio.to_thread(render)
        except Exception as exc:
            self.log("audio_error", label="warmup", error=repr(exc))
            return 0

    def cancel(self):
        self.token.set()
        self.token = threading.Event()

    @property
    def gated(self):
        return self.playing or time.perf_counter_ns() < self.closed_until

    def end_inquiry(self, q):
        if self.ptt_owner is q:
            self.ptt_tail = (time.perf_counter_ns() + TAIL_MS * 1_000_000, q.sid)
            self.ptt_owner = None

    def blocked_session(self):
        owner = self.ptt_owner
        if owner is not None:
            return owner.sid
        rendering = self.rendering_sid
        if rendering is not None:
            return rendering
        until, sid = self.ptt_tail
        return sid if time.perf_counter_ns() < until else None

    async def play(self, data, label, *, inquiry=False):
        if self.silent:
            self.log("playback_skipped", label=label)
            return True
        token = self.token
        return await asyncio.to_thread(self._write, data, label, token, inquiry)

    def _write(self, data, label, token, inquiry):
        with self.lock:
            if token.is_set():
                return False
            chunks = pieces(data, self.mode) if isinstance(data, str) else [data]
            first = True
            last_write = None
            opened = time.perf_counter_ns()
            stream = sd.OutputStream(samplerate=SR, channels=1, dtype="float32",
                                     latency="low", device=self.device, blocksize=0,
                                     **self.device_settings)
            # Cancelling an asyncio task does not stop a blocked PortAudio worker.
            if inquiry or label.endswith("/response"):
                self.rendering_sid = label.removesuffix("/response")
            try:
                self.log("stream_open", label=label, open_ms=(time.perf_counter_ns()-opened)/1e6)
                for index, chunk in enumerate(chunks):
                    if token.is_set():
                        break
                    x = self._render(chunk, inquiry, label) if isinstance(chunk, str) else chunk
                    for i in range(0, len(x), 320):
                        if token.is_set():
                            break
                        if first:
                            self.playing = True
                            stream.start()
                            self.log("play_start", label=label)
                        before_write = time.perf_counter_ns()
                        underflow = stream.write(x[i:i+320])
                        if i == 0 and last_write is not None:
                            self.log("segment_gap", label=label, index=index,
                                     gap_ms=(before_write-last_write)/1e6)
                        last_write = time.perf_counter_ns()
                        if first:
                            self.log("first_write", label=label)
                            first = False
                        if underflow:
                            self.log("output_underflow", label=label)
                if token.is_set():
                    stream.abort()
                else:
                    stream.stop()
                self.log("play_stop", label=label, interrupted=token.is_set())
            finally:
                try:
                    stream.close()
                finally:
                    self.closed_until = time.perf_counter_ns() + TAIL_MS*1_000_000
                    if inquiry or label.endswith("/response"):
                        self.ptt_tail = (self.closed_until, self.rendering_sid)
                        self.rendering_sid = None
                    self.playing = False
        return not token.is_set()


async def microphone(stream, output, duplex, send, interrupt, log, device=None):
    """Discard gated frames at acquisition; never replay an old microphone backlog."""
    blocks = queue.Queue(maxsize=12)
    generation = 0
    def callback(data, frames, timing, status):
        nonlocal generation
        key = duplex == "ptt" and bool(ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)
        # Drop protected frames at capture, including a key held across the whole inquiry.
        protected = output.blocked_session() if duplex == "ptt" else None
        muted = (duplex == "half" and output.gated) or (duplex == "ptt" and (not key or protected))
        try:
            blocks.put_nowait((None if muted else data[:, 0].copy(), generation,
                               bool(status), output.playing, protected, key))
        except queue.Full:
            generation += 1

    last, active, barge = 0, False, False
    with sd.InputStream(samplerate=SR, channels=1, blocksize=1600, dtype="float32",
                        callback=callback, device=device):
        while True:
            try:
                item = await asyncio.to_thread(blocks.get, True, .25)
            except queue.Empty:
                continue
            block, index, bad, playing, protected, key = item
            if protected:
                if key:
                    log("ptt_blocked", session_id=protected, frames=1600)
                if active:
                    stream.reset()  # Unlike key release, do not flush across roles.
                last, active, barge = index, False, False
                continue
            if index != last or bad:
                log("mic_gap", dropped=index-last, bad=bad)
                stream.reset()
                last, active, barge = index, False, False
            if block is None:
                if active:
                    if duplex == "ptt":
                        # Flush the last human utterance on key release.
                        until = stream.offset + len(stream.raw)
                        for _ in range(stream.end_ms//100+4):
                            for rec, _, _ in await asyncio.to_thread(stream.push, np.zeros(1600, "f"),
                                                                    valid_until=until):
                                await send(rec, barge)
                    stream.reset()
                    active, barge = False, False
                continue
            if not active and duplex == "ptt" and playing:
                interrupt()
                barge = True
            active = True
            loop = asyncio.get_running_loop()
            def on_voice():
                nonlocal barge
                if playing and duplex == "full":
                    barge = True
                    loop.call_soon_threadsafe(interrupt)
            for rec, _, _ in await asyncio.to_thread(stream.push, block, on_voice):
                await send(rec, barge)
                barge = False
