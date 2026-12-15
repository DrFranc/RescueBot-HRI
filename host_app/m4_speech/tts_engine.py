"""Windows SAPI, PCM in memory only. Each thread owns its COM objects."""
import re
import threading
import time
import numpy as np

_local = threading.local()
INQUIRY = "这里是救援探测机器人，请问您能听到吗？需要什么帮助，周围环境是否安全？"


def pieces(text, mode):
    if mode == "whole":
        return [text]
    return [v for v in re.split(r"(?<=[，。！？；,;!?])", text) if v.strip()]


def trim_prompt_tail(pcm):
    """Keep 120 ms after the last audible sample, including quiet consonants."""
    voiced = np.flatnonzero(np.abs(pcm) > 0.0005)
    if not len(voiced):
        return pcm
    return pcm[:voiced[-1]+1+1920]


def synthesize(text, *, inquiry=False, rate=None, trim=None, log=None, label=None):
    started = time.perf_counter_ns()
    if rate is None:
        rate = 4 if inquiry else 2
    if trim is None:
        trim = inquiry
    import pythoncom
    from win32com.client.dynamic import Dispatch
    if not hasattr(_local, "voice"):
        pythoncom.CoInitialize()
        voice = Dispatch("SAPI.SpVoice")
        voices = voice.GetVoices()
        for i in range(voices.Count):
            token = voices.Item(i)
            if "804" in token.GetAttribute("Language").split(";"):
                voice.Voice = token
                break
        else:
            raise RuntimeError("未找到 Windows 中文 SAPI 语音")
        _local.voice = voice
    stream = Dispatch("SAPI.SpMemoryStream")
    fmt = Dispatch("SAPI.SpAudioFormat")
    fmt.Type = 18  # SAFT16kHz16BitMono
    stream.Format = fmt
    voice = _local.voice
    # SAPI retains Rate across utterances. Never accelerate normal or emergency TTS.
    voice.Rate = rate
    voice.AllowAudioOutputFormatChangesOnNextSet = False
    voice.AudioOutputStream = stream
    voice.Speak(text, 16)  # SVSFIsNotXML
    raw = bytes(stream.GetData())
    if not raw or stream.Format.Type != 18:
        raise RuntimeError("SAPI returned empty or incompatible PCM")
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.
    if trim:
        pcm = trim_prompt_tail(pcm)
    if log:
        log("synthesis", label=label, rate=rate, trim=trim, samples=len(pcm),
            synth_ms=(time.perf_counter_ns()-started)/1e6)
    return pcm
