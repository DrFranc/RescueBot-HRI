"""Verify the real-device trial plan without a soundcard."""
import unittest
from harness.check_victims import plan


class R1Count(unittest.TestCase):
    def test_rehearsal_plan_and_original_default(self):
        self.assertEqual(len(plan(True)),20)
        self.assertEqual(plan(True,5),[(t,s) for t in range(1,6) for s in ("V01","V02")])
        self.assertEqual(len(plan(False)),2)
        with self.assertRaises(ValueError):
            plan(True,0)
        with self.assertRaises(ValueError):
            plan(False,5)
