import unittest
from run_vad_bench import classify_v2


class EndpointV2(unittest.TestCase):
    def test_cutoff_is_not_miss(self):
        row = classify_v2([],2800,1400,1550,800,800,True)
        self.assertEqual(row["outcome"],"censored")
        self.assertEqual(classify_v2([],2800,1400,1550,1800,800,False)["outcome"],"missed")

    def test_pause_and_unfinished_tail_can_coexist(self):
        r = classify_v2([dict(endpoint_ms=2450,ms=3372)],4660,2080,3500,740,800,True)
        self.assertTrue(r["pause_split"])
        self.assertEqual(r["outcome"], "censored")
        self.assertIsNone(r["latency_ms"])

    def test_extra_noise_segment_is_not_comma(self):
        r=classify_v2([dict(endpoint_ms=490,ms=900),dict(endpoint_ms=3110,ms=3600)],
                      2860,1740,2000,1300,300,False)
        self.assertFalse(r["pause_split"])
        self.assertEqual(r["latency_ms"],740)
