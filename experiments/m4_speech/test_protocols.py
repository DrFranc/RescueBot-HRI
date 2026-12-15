"""Protocol and arithmetic tests only. Arrays below are numeric mocks, not corpus data."""
import unittest
import numpy as np
from common import describe, lines
from make_scripts import prompts
from mix_noise import mix
from run_asr_bench import bootstrap, norm
from run_vad_bench import replay
from run_tts_bench import trial
from run_interrupt_bench import message
from plot_m4 import complete
from m6_arbitrator.arbitrator_core import ArbitratorCore


class Protocols(unittest.TestCase):
    def test_recording_scripts_and_m6_alert(self):
        texts = prompts()
        self.assertEqual([len(x) for x in texts.values()], [30,20,15])
        for tag, expected in texts.items():
            self.assertEqual([r["text"] for r in lines(tag+".csv")], expected)
        self.assertTrue(all("，" in t for t in texts["B"]))
        alert = ArbitratorCore().on_asr_text(dict(source_role="commander", is_final=True,
                                                  audio_status="ok", text="急停"))
        self.assertIn(texts["C"][1], [m.payload["text"] for m in alert.messages])

    def test_percentile_policy(self):
        self.assertNotIn("p95", describe(range(39)))
        self.assertIn("p95", describe(range(40)))
        self.assertEqual(describe([]), {"n":0})

    def test_mock_power(self):
        x = np.full(32,.1)
        n = np.tile([.2,-.2],16)
        y = mix(x,n,5)
        self.assertAlmostEqual(10*np.log10(np.mean(x*x)/np.mean((y-x)**2)), 5)
        np.testing.assert_allclose(mix(x,n,None), x)

    def test_paired_resampling_and_norm(self):
        rows = [[1,2,1],[2,3,1]]
        self.assertEqual(bootstrap(rows)["ci95"][0][2], 1.)
        self.assertEqual(norm(" 你好，Ａ区！"), "你好a区")

    def test_incomplete_conditions_fail(self):
        with self.assertRaises(ValueError):
            complete([], ["sid"], {("A01",)}, "mock")
        self.assertTrue(message("x","","cancel_only")["cancel_only"])
