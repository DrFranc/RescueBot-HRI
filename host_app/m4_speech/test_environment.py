"""Check the local assets when provisioned. No recording, playback or download."""
from pathlib import Path
import hashlib
import os
import unittest


class Environment(unittest.TestCase):
    def test_model_assets_if_installed(self):
        root = Path(os.getenv("RESCUEBOT_ASSETS_DIR", r"C:\rescuebot_assets")) / "models"
        if not (root / "SenseVoiceSmall").exists():
            self.skipTest("local M4 models not provisioned")
        for model, expected in [
            ("SenseVoiceSmall", "833ca2dcfdf8ec91bd4f31cfac36d6124e0c459074d5e909aec9cabe6204a3ea"),
            ("speech_fsmn_vad_zh-cn-16k-common-pytorch",
             "b3be75be477f0780277f3bae0fe489f48718f585f3a6e45d7dd1fbb1a4255fc5"),
        ]:
            with self.subTest(model=model):
                with (root / model / "model.pt").open("rb") as stream:
                    self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), expected)
                for name in ("config.yaml", "am.mvn", "configuration.json"):
                    self.assertTrue((root / model / name).is_file())
