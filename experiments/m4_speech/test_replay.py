"""Reproducible local replays. No microphones, speakers or transcripts in stdout."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import common
import controls


class Replay(unittest.TestCase):
    def test_frozen_audio_located_by_hash(self):
        with tempfile.TemporaryDirectory() as t:
            live = Path(t)/"V01.wav"
            old = live.parent/"archive"/"older"/live.name
            old.parent.mkdir(parents=True)
            old.write_bytes(b"old")
            live.write_bytes(b"new")
            with patch.object(controls,"victim_file",return_value=live):
                self.assertEqual(controls.historical("V01", common.sha(old)),old)
                with self.assertRaises(FileNotFoundError):
                    controls.historical("V01","unknown")

    def test_selfcheck_paths_never_log_user_speech(self):
        raw = (common.HERE/"check_stage.py").read_text(encoding="utf-8")
        self.assertNotIn("--log-dir experiments/m4_speech/selfcheck", raw)
        self.assertNotIn("host_app/m4_speech/main.py --dry-run",raw)
        self.assertIn("harness/check_victims.py",raw)

    def test_missing_replay_preserves_contract(self):
        import asyncio
        from harness.check_victims import check
        from audio_io import Output
        observe=lambda *a,**kw:None
        with patch.object(Path,"is_file",return_value=False):
            result=asyncio.run(check(None,observe,"V01",player=Output(observe,silent=True),
                                     expected="timeout_no_response"))
        self.assertEqual(result["final_count"],1)
        self.assertEqual(result["m5"],"no_response")
        self.assertTrue(result["passed"])
