"""Offline guards. These mocks never create a microphone or speaker stream."""
import asyncio
import json
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch
from common import HERE
import run_interrupt_bench as D
import run_tts_bench as C


class PlaybackPlan(unittest.TestCase):
    def test_echo_waits_before_any_output_or_capture(self):
        with patch.object(D,"required"), patch.object(D,"Trace"), \
                patch.object(sys,"argv",["D","--play","--echo-mic"]), \
                patch.object(D,"interrupt",new_callable=AsyncMock) as interrupt, \
                patch.object(D,"echo",new_callable=AsyncMock) as echo, \
                patch("builtins.input",side_effect=EOFError):
            with self.assertRaises(EOFError):
                asyncio.run(D.run())
            interrupt.assert_not_awaited()
            echo.assert_not_awaited()

    def test_wasapi_output_at_fixed_16k(self):
        import sounddevice as sd
        from audio_io import Output
        # Only negotiate the format on a WASAPI render endpoint, never open it.
        devices = [d for d in sd.query_devices() if d["max_output_channels"] and
                   "WASAPI" in sd.query_hostapis(d["hostapi"])["name"]]
        if not devices:
            self.skipTest("No WASAPI endpoint")
        dev = devices[-1]["index"]
        player = Output(lambda *a, **k: None, device=dev)
        sd.check_output_settings(device=dev, samplerate=16000, channels=1, dtype="float32",
                                 **getattr(player, "device_settings", {}))

    def test_message_only_needs_no_recordings(self):
        with tempfile.TemporaryDirectory() as d, patch("common.REC", Path(d)), \
                patch("common.NOISE", Path(d)), patch.object(D, "Trace"), \
                patch.object(sys, "argv", ["D", "--play"]), \
                patch.object(D, "interrupt", new_callable=AsyncMock) as interrupt:
            asyncio.run(D.run())
            interrupt.assert_awaited_once()

    def test_c_needs_no_recordings(self):
        with tempfile.TemporaryDirectory() as d, patch("common.REC", Path(d)), \
                patch("common.NOISE", Path(d)), patch.object(C, "Trace"), \
                patch.object(sys, "argv", ["C", "--play"]), \
                patch.object(C.subprocess, "check_output", return_value=json.dumps({"latency_ms":0})), \
                patch.object(C, "trial", new=AsyncMock(return_value={"latency_ms":0})) as trial:
            asyncio.run(C.run())
            self.assertEqual(trial.await_count, 122)
