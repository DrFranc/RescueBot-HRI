"""Only audio, clock and sensor inputs are mocked."""
import unittest
from harness.scenarios import scenario, CASES


class Integration(unittest.TestCase):
    def test_warmup_text_matches_m6(self):
        from tts_engine import INQUIRY
        from m6_arbitrator.arbitrator_core import DEFAULT_INQUIRY_TEXT
        self.assertEqual(INQUIRY, DEFAULT_INQUIRY_TEXT)


def case_test(case):
    def run(self):
        row = scenario(case)
        self.assertEqual(row["final_count"], int(case != "estop"))
        print(row)
    return run


for case in CASES:
    setattr(Integration, "test_" + case, case_test(case))
