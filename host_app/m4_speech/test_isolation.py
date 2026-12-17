"""PTT and request ordering with a mock PortAudio callback and mock clock."""
import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch
import numpy as np
from audio_io import Output, microphone
from main import App
from m4_core import REQUEST, Core, Recognition
from test_core import req


class Isolation(unittest.IsolatedAsyncioTestCase):
    async def press(self, app):
        log, send, interrupt = Mock(), AsyncMock(), Mock()
        ready = asyncio.Event()
        def fake(**kwargs):
            kwargs["callback"](np.ones((1600,1),"f"),1600,None,False)
            ready.set()
            return MockContext()
        stream = Mock()
        stream.push.return_value = [(Recognition(["模拟"],.9,12,"ok"),0,0)]
        with patch("audio_io.sd.InputStream",side_effect=fake), patch(
                "audio_io.ctypes.windll.user32.GetAsyncKeyState",return_value=0x8000):
            task = asyncio.create_task(microphone(stream,app.output,"ptt",send,interrupt,log))
            await asyncio.wait_for(ready.wait(),1)
            for _ in range(100):
                if send.await_count or log.called:
                    break
                await asyncio.sleep(.005)
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
        return stream,send,interrupt,[c.args[0] for c in log.call_args_list]

    async def test_ptt_block_prompt_response_tail(self):
        app = App(Mock(),Output(Mock(),silent=True),Mock(),send=AsyncMock())
        async def play(*args,**kwargs):
            stream,send,interrupt,events = await self.press(app)
            checks.append((stream.push.call_count,send.await_count,interrupt.call_count,events))
            return True
        app.output.play = play
        app.engine.file.return_value=Recognition()
        checks=[]
        with patch("main.load_wav",return_value=np.ones(1600)), patch("main.Path.is_file",return_value=True):
            app.receive(REQUEST,req())
            await asyncio.wait_for(app.drain(),3)
            await play()
        await app.close()
        self.assertEqual(checks,[(0,0,0,["ptt_blocked"])]*3)

    async def test_ordinary_speech_still_interruptible(self):
        app = App(Mock(),Output(Mock(),silent=True),Mock())
        app.output.playing=True
        stream,send,interrupt,events = await self.press(app)
        interrupt.assert_called_once()
        send.assert_awaited_once()
        self.assertTrue(send.await_args.args[1])

    async def test_cancelled_request_waits_for_soundcard_close_and_tail(self):
        import threading
        from config import TAIL_MS
        from types import SimpleNamespace
        started, release = threading.Event(), threading.Event()
        player = Output(Mock())
        q = SimpleNamespace(sid="test")
        player.ptt_owner = q
        def delay(data):
            started.set()
            release.wait(2)
            return False
        clock = [1_000_000_000]
        with patch("audio_io.sd.OutputStream") as constructor, patch(
                "audio_io.time.perf_counter_ns",side_effect=lambda:clock[0]):
            constructor.return_value.write.side_effect = delay
            task=asyncio.create_task(player.play(np.ones(640,"f"),"test/response"))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait,1))
                player.cancel()
                player.end_inquiry(q)
                clock[0]+=(TAIL_MS+1)*1_000_000
                self.assertEqual(player.blocked_session(),q.sid)
            finally:
                release.set()
                await task
            self.assertEqual(player.blocked_session(),q.sid)
            clock[0]+=TAIL_MS*1_000_000
            self.assertIsNone(player.blocked_session())

    def test_new_target_replaces_active_ignores_stale(self):
        core=Core()
        msg=req()
        old=core.begin(msg)
        new=core.begin(dict(msg,target_id="V02",session_id="new",ts_ms=msg["ts_ms"]+1))
        self.assertIsNotNone(new)
        self.assertIsNone(core.finish(old,Recognition()))
        for ts in (msg["ts_ms"]-1,msg["ts_ms"]+1):
            self.assertIsNone(core.begin(dict(msg,session_id="unknown",ts_ms=ts)))
        self.assertEqual(core.finish(new,Recognition())["target_id"],"V02")
        self.assertIsNone(core.begin(dict(msg,session_id="unknown",ts_ms=msg["ts_ms"])))

    async def test_new_target_only_one_response(self):
        send=AsyncMock()
        app=App(Mock(),Output(Mock(),silent=True),Mock(),send=send)
        first=req()
        with patch("main.Path.is_file",return_value=False):
            app.receive(REQUEST,first)
            app.receive(REQUEST,dict(first,target_id="V02",ts_ms=first["ts_ms"]+5))
            await asyncio.wait_for(app.drain(),1)
        self.assertEqual([c.args[1]["target_id"] for c in send.await_args_list],["V02"])
        await app.close()


class MockContext:
    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass
