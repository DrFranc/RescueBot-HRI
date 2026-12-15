"""Synthetic faults only. No speakers, models, or network service needed."""
import asyncio
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

import numpy as np
from audio_io import Output
from bridge import serve
from m4_core import Core, REQUEST, TTS, Recognition
from test_core import req, say
from main import App


class Recovery(IsolatedAsyncioTestCase):
    def setUp(self):
        self.events, self.sent = [], []
        async def send(topic, msg):
            self.sent.append(msg)
        def log(name, **fields):
            self.events.append(name)
        self.app = App(Mock(), Output(log, silent=True), log, send=send)
        self.app.engine.file.return_value = Recognition(["模拟"], .9, 10., "ok", "mock")

    async def asyncTearDown(self):
        await self.app.close()

    async def test_late_publish_keeps_process(self):
        q = self.app.core.begin(req())
        q.start -= 11_001_000_000
        await self.app.publish(Recognition().payload(q.sid, q.target), q)
        self.assertIn("budget_overrun", self.events)

    async def test_audio_error_then_next_request(self):
        self.app.output.play = AsyncMock(side_effect=[OSError("mock unplug"), True])
        with patch.object(Path, "is_file", return_value=False):
            for sid in ("broken", "next"):
                self.app.receive(REQUEST, req(sid))
                await asyncio.wait_for(self.app.drain(), 1)
        self.assertIn("audio_error", self.events)
        self.assertEqual([m["session_id"] for m in self.sent], ["next"])

    async def test_reconnect_backoff_and_resubscribe(self):
        from contextlib import asynccontextmanager
        import json
        sends, sleeps = [], []
        @asynccontextmanager
        async def connect(*args, **kwargs):
            if len(sleeps) < 5:
                raise OSError("mock offline")
            class Socket:
                async def send(self, s):
                    sends.append(json.loads(s)["op"])
                async def __aiter__(self):
                    if False:
                        yield None
            yield Socket()
        async def sleep(delay):
            sleeps.append(delay)
            if len(sends) == 6:
                raise asyncio.CancelledError
        with patch("bridge.connect", connect), patch("bridge.asyncio.sleep", sleep):
            with self.assertRaises(asyncio.CancelledError):
                await serve("ws://localhost", self.app, False, None)
        self.assertEqual(sleeps[:5], [1, 2, 4, 8, 8])
        self.assertEqual(sends, ["advertise", "subscribe", "subscribe"]*2)
        self.assertIn("bridge_reconnect", self.events)

    async def test_cached_inquiry_stream_metrics(self):
        out = Output(self.app.log)
        with patch("audio_io.sd.OutputStream") as ctor, patch(
                "audio_io.synthesize", return_value=np.ones(600, "f")) as synth:
            ctor.return_value.write.return_value = False
            await out.prewarm()
            before = synth.call_count
            from tts_engine import INQUIRY
            await out.play(INQUIRY, "s", inquiry=True)
            self.assertGreater(before, 0)
            self.assertEqual(synth.call_count, before)
            await out.play("不同文本。", "s", inquiry=True)
            self.assertGreater(synth.call_count, before)
            await out.play(INQUIRY, "ordinary")
            self.assertGreater(synth.call_count, before+1)
        for name in ("stream_open", "segment_gap", "cache_miss", "cache_hit"):
            self.assertIn(name, self.events)

    async def test_barge_preserves_inquiry_and_offers_commander(self):
        async def play(data, label, *, inquiry=False):
            token = self.app.output.token
            self.app.receive(TTS, say())
            self.app.barge()
            self.assertFalse(self.app.core.pending)
            if inquiry:
                await self.app.commander(Recognition(["模拟"], .9, 12., "ok"), True)
            return not token.is_set()
        self.app.output.play = play
        with patch.object(Path, "is_file", return_value=True), patch(
                "main.load_wav", return_value=np.zeros(4000)):
            self.app.receive(REQUEST, req())
            await asyncio.wait_for(self.app.drain(), 1)
        self.assertEqual([(m["source_role"], m["audio_status"]) for m in self.sent],
                         [("commander", "ok"), ("victim_sim", "ok")])

    def test_restart_idle_and_old_packet(self):
        c = Core()
        msg = req()
        first = c.begin(msg)
        c.finish(first, Recognition())
        self.assertIsNone(c.begin(dict(msg)))
        new = c.begin(dict(msg, ts_ms=msg["ts_ms"]+2))
        self.assertIsNotNone(new)
        self.assertIsNone(c.begin(dict(msg, ts_ms=msg["ts_ms"]+1)))
        self.assertIs(c.active, new)

    async def test_restart_supersedes_inflight(self):
        started = asyncio.Event()
        async def play(*args, **kwargs):
            if not started.is_set():
                started.set()
                await asyncio.sleep(3)
            return True
        self.app.output.play = play
        msg = req()
        with patch.object(Path, "is_file", return_value=False):
            self.app.receive(REQUEST, msg)
            await asyncio.wait_for(started.wait(), 1)
            old = self.app.inquiry
            self.app.receive(REQUEST, dict(msg, ts_ms=msg["ts_ms"]+1))
            self.assertIsNot(old, self.app.inquiry)
            await asyncio.wait_for(self.app.drain(), 1)
        self.assertTrue(old.cancelled())
        self.assertIn("superseded", self.events)
        self.assertEqual(len(self.sent), 1)
