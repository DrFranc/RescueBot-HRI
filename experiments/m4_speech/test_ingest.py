"""No recordings, models or live devices. Synthetic boundaries only."""
import unittest
import numpy as np
from common import NOISES


class ImportChecks(unittest.TestCase):
    def test_approved_two_backgrounds(self):
        self.assertEqual(NOISES, ("machine", "wind"))

    def test_segmentation_keeps_short_pause(self):
        from ingest_takes import detect
        levels = np.full(700, -60.)
        for i in (250, 344, 439):
            levels[i:i+5] = -20
        # Gaps of 89 and 90 frames straddle the unmodified 1.8 s split.
        self.assertEqual(detect(levels, -60), [(250,349),(439,444)])

    def test_energy_annotation_ignores_two_frame_click(self):
        from ingest_takes import energy_end
        levels = np.full(200, -60.)
        levels[90:93] = -40
        levels[150:152] = -20
        self.assertEqual(energy_end(levels,-60), 1860)

    def test_short_tail_flag_does_not_hide_miss(self):
        from run_vad_bench import classify
        result = classify([], 2200, 800, 1200, 950)
        self.assertTrue(result["short_tail"] and result["missed"])
        self.assertIsNone(result["latency_ms"])

    def test_split_marked_only_if_endpoint_in_pause(self):
        from run_vad_bench import classify
        finals = [dict(endpoint_ms=900,ms=1640), dict(endpoint_ms=2010,ms=2760)]
        row = classify(finals, 2050, 800, 1200, 1600)
        self.assertTrue(row["split"] and row["pause_split"])
        self.assertEqual(row["latency_ms"],710)
        self.assertFalse(classify(finals,2050,920,1200,1600)["pause_split"])
