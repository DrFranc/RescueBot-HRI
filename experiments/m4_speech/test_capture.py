import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from websockets.asyncio.server import serve
from live_capture import select_device, observe_once, sanitize, flags


class Prepare(unittest.TestCase):
    def test_device_selection_without_hardware(self):
        devices=[dict(name=name, index=i, max_output_channels=2, max_input_channels=0,hostapi=i)
                 for i,name in enumerate(["USB audio","USB audio","other USB"])]
        apis=[{"name":s} for s in ("MME","Windows WASAPI","MME")]
        self.assertEqual(select_device(devices,apis,"output",0,""),1)
        self.assertEqual(select_device(devices,apis,"output",0,"other"),2)
        for bad in ("USB","missing"):
            with self.assertRaises(ValueError):
                select_device(devices,apis,"output",0,bad)
        with self.assertRaises(ValueError):
            select_device(devices,apis,"input",0,"")

    def test_missing_rehearsal_separate_from_assets(self):
        from live_capture import select_case
        from common import ASSETS
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertEqual(select_case("normal",root,None)[0],ASSETS/"victim_audio")
            folder,status=select_case("missing",root,None)
            self.assertEqual(status,"timeout_no_response")
            self.assertFalse(any(folder.iterdir()))
            (folder/"unexpected.wav").touch()
            with self.assertRaises(ValueError):
                select_case("missing",root,None)

    def test_half_default_and_strict_mock(self):
        args=flags(True,"half",None,None,Path("demo"))
        self.assertTrue(args.dry_run and args.no_mic)
        self.assertFalse(args.play or args.bridge)
        live=flags(False,"ptt",2,13,Path("demo"))
        self.assertTrue(live.bridge and live.heartbeat)
        self.assertEqual((live.duplex,live.vad_end_ms,live.tts_mode),("ptt",800,"split"))

    def test_dont_export_speech_or_clues(self):
        row=dict(text="急停",source_role="commander",audio_status="ok",is_final=True)
        self.assertTrue(sanitize("/hri/asr_text",row)["voice_estop"])
        self.assertFalse(sanitize("/hri/asr_text",dict(row,source_role="victim_sim"))["voice_estop"])
        for topic in ("/hri/task_cmd","/hri/asr_text","/system/state","/hri/victim_audio_req"):
            data=dict(row,params={"clues":["secret"]},reply_text="secret",inquiry_text="secret")
            self.assertNotIn("secret",str(sanitize(topic,data)))
            self.assertNotIn("急停",str(sanitize(topic,data)))


class Observer(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_subscriptions_loopback(self):
        seen=[]
        async def peer(ws):
            for _ in range(4):
                seen.append(json.loads(await ws.recv()))
            packet=dict(state="IDLE",ts_ms=7,text="private")
            await ws.send(json.dumps(dict(op="publish",topic="/system/state",msg={"data":json.dumps(packet)})))
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"observer.jsonl"
            async with serve(peer,"127.0.0.1",0) as server:
                url="ws://127.0.0.1:"+str(server.sockets[0].getsockname()[1])
                await asyncio.wait_for(observe_once(url,p),3)
            self.assertEqual([r["op"] for r in seen],["subscribe"]*4)
            self.assertEqual(len({r["topic"] for r in seen}),4)
            row=json.loads(p.read_text(encoding="utf8"))
            self.assertEqual(row["payload"],dict(state="IDLE",ts_ms=7))
