import unittest
import numpy as np
from rescore_a import counted, stats, voice_db


class ScoreTests(unittest.TestCase):
    def test_action_is_not_agreement(self):
        r=dict(sid="A01",status="low_snr_rejected",matches_clean=True,rejected=True)
        self.assertFalse(counted(r,["reject",{}],""))
        r.update(sid="A24",status="ok")
        self.assertTrue(counted(r,None,"紧急停止"))
        self.assertFalse(counted(r,None,"暂停"))

    def test_short_utterance_not_overweighted(self):
        base=dict(matches_clean=True,correct=True,status="ok")
        s=stats([dict(base,reference="12",transcript="1",cer=.5),
                 dict(base,reference="12345678",transcript="12345678",cer=0.)])
        self.assertEqual((s["pooled_cer"],s["sentence_cer"]),(.1,.25))

    def test_voice_span_only(self):
        self.assertAlmostEqual(voice_db(np.array([0,0,1,1]),np.ones(4),slice(2,4),0),3.0103,4)
