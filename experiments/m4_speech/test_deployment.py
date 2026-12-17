"""No microphone, no SAPI output and no real model needed."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import asyncio

from live_capture import flags, capture

HERE = Path(__file__).resolve().parent


class Deployment(unittest.TestCase):
    def test_launcher_arguments(self):
        for name in ("pack_assets.ps1", "setup_host.ps1", "rehearse_live.ps1"):
            self.assertTrue((HERE/name).is_file(), name)
        self.assertIn("$Url", (HERE/"rehearse_live.ps1").read_text(encoding="utf8"))

    def test_loopback_lan_and_bad_urls(self):
        def launch(url):
            return flags(False,"ptt",3,4,HERE,url)
        self.assertEqual(flags(False,"half",3,4,HERE).url,"ws://127.0.0.1:9090")
        self.assertEqual(launch("ws://192.168.1.22:9090").url, "ws://192.168.1.22:9090")
        for bad in ("https://host:9090", "ws://user@host:9090", "ws://:9090",
                    "ws://host:65536","ws://host:0","ws://host:9090?key=test","ws://a b:80"):
            with self.subTest(url=bad), self.assertRaises(ValueError):
                launch(bad)

    def test_observer_uses_same_address(self):
        async def run(*args, **kwargs):
            await asyncio.sleep(0)
        url = "ws://192.168.1.22:9090"
        params = flags(False,"half",1,2,HERE,url)
        with patch("live_capture.observer",new_callable=AsyncMock) as watch, \
                patch("live_capture.m4.run",new=run):
            asyncio.run(capture(params,object(),HERE,None))
        watch.assert_awaited_once_with(url,HERE/"observer.jsonl")

    def test_manifest_is_exact_and_fail_closed(self):
        from deploy_assets import FILES, pack, verify, install_files
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp)/"source"
            dst = Path(temp)/"export"
            for name in (*FILES,"m4_logs/private.jsonl","victim_audio/V03.wav",
                         "models/SenseVoiceSmall/personal.txt","m4_raw/take1.m4a"):
                path = src/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(b"fixture")
            pack(src,dst)
            self.assertEqual(len(verify(dst)),13)
            self.assertEqual({p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file()},
                             set(FILES)|{"manifest.json"})
            with self.assertRaises(ValueError):
                pack(src,dst)
            target=Path(temp)/"target"
            install_files(dst,target)
            self.assertEqual((target/FILES[0]).read_bytes(),b"fixture")
            (target/FILES[0]).write_bytes(b"never overwrite")
            with self.assertRaises(ValueError):
                install_files(dst,target)
            self.assertEqual((target/FILES[0]).read_bytes(),b"never overwrite")
            (dst/FILES[0]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify(dst)
            (dst/FILES[0]).write_bytes(b"fixture")
            path=dst/"manifest.json"
            data=json.loads(path.read_text("utf8"))
            data["files"][0]["path"]="../escape"
            path.write_text(json.dumps(data),encoding="utf8")
            with self.assertRaises(ValueError):
                verify(dst)
