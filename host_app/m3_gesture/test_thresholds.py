import unittest
from gesture_fsm import GestureFSM


class ThresholdTests(unittest.TestCase):
    def test_entry_boundaries(self):
        cases = [
            ("Open_Palm", 0.63, 120),
            ("Thumb_Down", 0.68, 400),
            ("Closed_Fist", 0.75, 400),
            ("Thumb_Up", 0.63, 400),
            ("Victory", 0.75, 400),
        ]
        for label, threshold, hold in cases:
            with self.subTest(label=label):
                f = GestureFSM()
                self.assertIsNone(f.update(label, threshold - 0.001, 0, 1000))
                self.assertEqual(f.state, "IDLE")
                self.assertIsNone(f.update(label, threshold, 10, 1010))
                self.assertEqual(f.state, "CANDIDATE")
                self.assertIsNone(f.update(label, threshold, 10 + hold - 1, 1009 + hold))
                event = f.update(label, threshold, 10 + hold, 1010 + hold)
                self.assertIsNotNone(event)
                self.assertEqual(event["gesture"], label)
                self.assertEqual(event["hold_ms"], hold)
                self.assertIsNone(f.update(label, threshold, 20 + hold, 1020 + hold))

    def test_palm_preemption_uses_new_threshold(self):
        f = GestureFSM()
        f.update("Victory", 0.9, 0, 1000)
        self.assertIsNotNone(f.update("Victory", 0.9, 400, 1400))
        self.assertIsNone(f.update("Open_Palm", 0.63, 410, 1410))
        event = f.update("Open_Palm", 0.63, 530, 1530)
        self.assertEqual(event["gesture"], "Open_Palm")


if __name__ == "__main__":
    unittest.main()
