"""No microphone, keyboard input, network, or ASR model in these tests."""
import asyncio
import unittest
from types import SimpleNamespace
import numpy as np
from common import HERE
from m4_core import Recognition
from run_ptt_window import key_window, replay, export_rows


class PTT(unittest.TestCase):
    def test_boundaries_use_recorded_environment(self):
        src=np.arange(48000,dtype="f")
        y=key_window(src,[1.0,2.0],100,200)
        np.testing.assert_array_equal(y, src[14400:35200])
        with self.assertRaises(ValueError):
            key_window(src,[.1,2.0],500,0)

    def test_release_uses_actual_microphone_handler(self):
        calls=[]
        class Fake:
            offset=0
            end_ms=800
            raw=np.zeros(0,dtype="f")
            def push(self,x,on_start=None,valid_until=None):
                calls.append((len(x),valid_until,float(np.sum(x))))
                self.raw=np.r_[self.raw,x]
                return [(Recognition(["急停"],.8,11,"ok"),0,0)] if len(calls)==5 else []
            def reset(self):
                calls.append("reset")
        results=asyncio.run(replay(Fake(),np.ones(3280,dtype="f")))
        self.assertEqual([c[0] for c in calls[:3]],[1600,1600,80])
        self.assertEqual(calls[3:-1],[(1600,3280,0.)]*12)
        self.assertEqual(calls[-1],"reset")
        self.assertEqual(len(results),1)
        self.assertTrue(results[0]["hit"])

    def test_no_missing_trials_accepted(self):
        with self.assertRaises(ValueError):
            export_rows([],None)
