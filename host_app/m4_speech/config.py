import os
from pathlib import Path

ASSETS = Path(os.environ.get("RESCUEBOT_ASSETS_DIR", r"C:\rescuebot_assets"))
SAMPLE_RATE = 16000
VAD_MODEL = ASSETS / "models" / "speech_fsmn_vad_zh-cn-16k-common-pytorch"
ASR_MODEL = ASSETS / "models" / "SenseVoiceSmall"
VICTIM = ASSETS / "victim_audio"
# Temporary hypothesis. Freeze before collecting experiment A, review with M5 afterwards.
LOW_SNR_DB = 3.0
SNR_SCALE_DB = 4.0
TAIL_MS = 300
BLOCK_MS = 100
