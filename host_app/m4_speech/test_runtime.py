"""Mock audio events and a loopback rosbridge. No sensor access, no quality metrics."""
import asyncio
import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock, patch
from pathlib import Path
import threading

import numpy as np
from websockets.asyncio.server import serve as mock_bridge
from m4_core import Recognition, ASR, REQUEST, TTS, packet
import main
from asr_engine import Engine, estimate_snr, confidence
from audio_io import Output, victim_file
from bridge import serve
from test_core import req, say
from tts_engine import pieces, trim_prompt_tail


class Signals(TestCase):
    def test_trim_only_sapi_trailing_silence(self):
        x = np.zeros(13000, "f")
        x[120:200] = .08
        x[8000] = .001  # quiet final consonant behind an internal pause
        np.testing.assert_array_equal(trim_prompt_tail(x), x[:9921])
        np.testing.assert_array_equal(trim_prompt_tail(x[:8300]), x[:8300])

    def test_energy_from_samples(self):
        x = np.ones(3200)
        x[800:2400] *= np.sqrt(11.)
        self.assertAlmostEqual(estimate_snr(x, [(800, 2400)]), 10)
        self.assertIsNone(estimate_snr(x, [(0, len(x))]))
        self.assertLess(confidence(0), confidence(10))

    def test_no_asr_when_vad_empty(self):
        engine = Engine.__new__(Engine)
        engine.log, engine.vad, engine.recognizer, engine.lock = Mock(), Mock(), Mock(), threading.Lock()
        engine.vad.generate.return_value = [{"value": []}]
        self.assertEqual(engine.file(np.zeros(16000, "f")).status, "timeout_no_response")
        engine.recognizer.generate.assert_not_called()

    def test_split_and_paths(self):
        self.assertEqual(pieces("你好，收到。", "split"), ["你好，", "收到。"])
        self.assertEqual(pieces("你好，收到。", "whole"), ["你好，收到。"])
        with self.assertRaises(ValueError):
            victim_file("../demo")


class Runtime(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.outbox = []
        async def send(topic, obj):
            self.outbox.append(obj)
        self.app = main.App(Mock(), Output(Mock(), silent=True), Mock(), send=send)
        self.speaker = asyncio.create_task(self.app.speaker())

    async def asyncTearDown(self):
        self.speaker.cancel()
        await self.app.close()
        await asyncio.gather(self.speaker, return_exceptions=True)

    async def test_victim_aggregated_once_and_thresholds_separate(self):
        self.app.engine.file.return_value = Recognition(["第一段", "第二段"], .7, 7., "ok", "mock")
        x = np.zeros(5000)
        with patch.object(Path, "is_file", return_value=True), patch("main.load_wav", return_value=x):
            self.app.receive(REQUEST, req())
            await asyncio.wait_for(self.app.drain(), 1)
            self.app.engine.file.assert_called_once_with(x, True, 800)
        self.assertEqual([m["text"] for m in self.outbox], ["第一段第二段"])

    async def test_interruption_during_prompt(self):
        started = asyncio.Event()
        async def mock_play(data, label, *, inquiry=False):
            if data == "问":
                self.assertTrue(inquiry)
                started.set()
                await asyncio.sleep(3)
            return True
        self.app.output.play = mock_play
        self.app.receive(REQUEST, req())
        await asyncio.wait_for(started.wait(), 1)
        self.app.receive(TTS, say("急停", estop=True))
        await asyncio.wait_for(self.app.drain(), 1)
        self.assertEqual(self.outbox, [])

    async def test_mock_bridge_end_to_end(self):
        seen = []
        received = asyncio.Event()
        async def peer(ws):
            for _ in range(4):
                seen.append(json.loads(await ws.recv())["topic"])
            await ws.send(json.dumps(dict(op="publish", topic=REQUEST, msg={"data": json.dumps(req())})))
            while True:
                frame = json.loads(await ws.recv())
                seen.append(frame["topic"])
                if frame["topic"] == ASR:
                    self.outbox.append(json.loads(frame["msg"]["data"]))
                    received.set()
                    return
        with patch.object(Path, "is_file", return_value=False):
            async with mock_bridge(peer, "127.0.0.1", 0) as server:
                url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
                task = asyncio.create_task(serve(url, self.app, True, None))
                try:
                    await asyncio.wait_for(received.wait(), 4)
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(seen[:4], [ASR, "/system/heartbeat", TTS, REQUEST])
        self.assertIn("/system/heartbeat", seen[4:])
        self.assertEqual(self.outbox[0]["audio_status"], "timeout_no_response")
