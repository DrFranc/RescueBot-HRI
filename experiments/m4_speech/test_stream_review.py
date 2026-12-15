import unittest
import numpy as np
import common
from run_estop_stream import rolling_db, hit, natural


class StreamReview(unittest.TestCase):
    def test_reference_precedes_start(self):
        x = np.repeat([.1, .2, .9], 8000)
        self.assertIsNone(rolling_db(x, 7999, 16000))
        self.assertAlmostEqual(rolling_db(x, 8000, 16000), 4.771, places=3)

    def test_rejected_text_never_counts(self):
        self.assertTrue(hit("ok", "紧急停止"))
        self.assertFalse(hit("low_snr_rejected", "紧急停止"))
        self.assertFalse(hit("ok", "暂停"))

    def test_temporal_neighbors_in_same_take(self):
        marks = [dict(source=i, voice=[t,t+1], sid=s) for i,t,s in
                 [(1,1,"prev"), (1,3,"cur"), (3,4,"other"), (1,6,"next")]]
        self.assertEqual(natural(marks, "cur"), (2.3,5.7))
