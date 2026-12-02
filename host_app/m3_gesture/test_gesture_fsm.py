import unittest
from gesture_fsm import GestureFSM


class GestureFSMTests(unittest.TestCase):
    def feed(self, fsm, label, score, ms):
        return fsm.update(label, score, ms, 1800000000000 + ms)

    def test_hold_and_no_repeat(self):
        f = GestureFSM()
        self.assertIsNone(self.feed(f, "Closed_Fist", 0.9, 0))
        self.assertIsNone(self.feed(f, "Closed_Fist", 0.9, 399))
        event = self.feed(f, "Closed_Fist", 0.9, 400)
        self.assertEqual(event["gesture"], "Closed_Fist")
        self.assertEqual(event["hold_ms"], 400)
        self.assertIsNone(self.feed(f, "Closed_Fist", 0.9, 800))
        self.assertIsNone(self.feed(f, "Closed_Fist", 0.6, 900))
        self.assertEqual(f.state, "ACTIVE")

    def test_release_and_rearm(self):
        f = GestureFSM()
        self.feed(f, "Victory", 0.9, 0)
        first = self.feed(f, "Victory", 0.9, 400)
        self.feed(f, "None", 0.0, 500)
        self.feed(f, "None", 0.0, 799)
        self.assertEqual(f.state, "ACTIVE")
        self.feed(f, "None", 0.0, 800)
        self.assertEqual(f.state, "IDLE")
        self.feed(f, "Victory", 0.9, 900)
        second = self.feed(f, "Victory", 0.9, 1300)
        self.assertNotEqual(first["event_id"], second["event_id"])

    def test_estop_preempts_active(self):
        f = GestureFSM()
        self.feed(f, "Closed_Fist", 0.9, 0)
        self.feed(f, "Closed_Fist", 0.9, 400)
        self.feed(f, "Open_Palm", 0.9, 410)
        self.assertIsNone(self.feed(f, "Open_Palm", 0.9, 529))
        event = self.feed(f, "Open_Palm", 0.9, 530)
        self.assertEqual(event["gesture"], "Open_Palm")
        self.assertEqual(event["hold_ms"], 120)
        self.assertIsNone(self.feed(f, "Open_Palm", 0.9, 900))

    def test_candidate_interruption(self):
        f = GestureFSM()
        self.feed(f, "Victory", 0.9, 0)
        self.feed(f, "Victory", 0.6, 200)
        self.assertEqual(f.state, "IDLE")
        self.feed(f, "Victory", 0.9, 300)
        self.assertIsNone(self.feed(f, "Victory", 0.9, 699))
        self.assertIsNotNone(self.feed(f, "Victory", 0.9, 700))

    def test_no_hand_and_unwanted_labels(self):
        f = GestureFSM()
        for ms in range(0, 1001, 20):
            self.assertIsNone(self.feed(f, "None", 0.0, ms))
        for ms in range(1020, 2021, 20):
            self.assertIsNone(self.feed(f, "Pointing_Up", 0.99, ms))
        self.assertEqual(f.state, "IDLE")

    def test_backwards_time_rejected(self):
        f = GestureFSM()
        self.feed(f, "None", 0.0, 100)
        with self.assertRaises(ValueError):
            self.feed(f, "None", 0.0, 99)


if __name__ == "__main__":
    unittest.main()
