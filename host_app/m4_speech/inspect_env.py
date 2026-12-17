"""Read-only preflight. Does not record, play, fetch or connect to the bridge."""
import hashlib
import os
import sys
from importlib.metadata import version
from pathlib import Path

import sounddevice as sd
from win32com.client.dynamic import Dispatch

root = Path(os.environ.get("RESCUEBOT_ASSETS_DIR", r"C:\rescuebot_assets"))
print("# M4 环境检查\n")
print("Python", sys.version, sys.executable)
for package in ("funasr", "torch", "torchaudio", "modelscope", "numpy", "scipy",
                "soundfile", "sounddevice", "websockets", "pywin32", "matplotlib"):
    print("-", package, version(package))
print("\n## 本地模型文件与 SHA-256\n")
for model in ("SenseVoiceSmall", "speech_fsmn_vad_zh-cn-16k-common-pytorch"):
    base = root / "models" / model
    for filename in ("am.mvn", "model.pt", "config.yaml", "configuration.json"):
        if not (base / filename).is_file():
            raise FileNotFoundError(base / filename)
    for path in sorted(base.iterdir()):
        if path.is_file():
            with path.open("rb") as stream:
                print("-", path, path.stat().st_size, "bytes", hashlib.file_digest(stream, "sha256").hexdigest())
print("\n## SAPI 语音\n")
voices = Dispatch("SAPI.SpVoice").GetVoices()
for i in range(voices.Count):
    token = voices.Item(i)
    print("-", token.GetDescription(), token.GetAttribute("Language"))
print("\n## PortAudio 设备\n")
print("默认输入输出序号", sd.default.device)
for i, d in enumerate(sd.query_devices()):
    print("-", i, d["name"], sd.query_hostapis(d["hostapi"])["name"],
          "输入", d["max_input_channels"], "输出", d["max_output_channels"],
          "采样率", int(d["default_samplerate"]))
print("\n设备枚举不代表实际拾音或外放验收。")
