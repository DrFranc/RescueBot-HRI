"""Mock time and transcripts. These tests measure logic only."""
import unittest
from m4_core import Core, Recognition, REQUEST, TTS, packet


def req(sid="s", timeout=8000):
    return packet(REQUEST, session_id=sid, target_id="V01", inquiry_text="问", timeout_ms=timeout)


def say(text="播报", replace=False, cancel=False, estop=False):
    return packet(TTS, session_id="s", target_role="commander", text=text,
                  priority="estop" if estop else "normal", interrupt_current=replace, cancel_only=cancel)


class TestCore(unittest.TestCase):
    def setUp(self):
        self.ns = 0
        self.events = []
        self.core = Core(lambda e, **kw: self.events.append((e, kw)), lambda: self.ns)

    def test_one_final_and_exact_ids(self):
        msg_in = req()
        q = self.core.begin(msg_in)
        self.assertIsNone(self.core.begin(dict(msg_in)))
        self.assertIsNone(self.core.begin(dict(req("other"), ts_ms=msg_in["ts_ms"])))
        r = Recognition(["请", "帮忙"], .7, 8., "ok", "mock")
        msg = self.core.finish(q, r)
        self.assertEqual((msg["session_id"], msg["target_id"], msg["source_role"]),
                         ("s", "V01", "victim_sim"))
        self.assertTrue(msg["is_final"])
        self.assertFalse(msg["is_barge_in"])
        self.assertEqual(msg["text"], "请帮忙")
        self.assertIsNone(self.core.finish(q, r))
        self.assertIsNone(self.core.begin(dict(msg_in)))

    def test_rejections_do_not_leak_speech(self):
        for status in ("low_snr_rejected", "timeout_no_response"):
            q = self.core.begin(req(status))
            msg = self.core.finish(q, Recognition(["急停"], .1, -2., status, "mock"))
            self.assertEqual(msg["text"], "")
            self.assertEqual(msg["audio_status"], status)
            self.assertTrue(msg["is_final"])

    def test_shortened_deadline(self):
        q = self.core.begin(req())
        self.ns = 7_500_000_000
        self.assertEqual(self.core.wait_budget(q), 3500)
        self.assertTrue(self.events[-1][1]["shortened"])
        self.ns = 11_000_000_000
        self.assertEqual(self.core.finish(q, Recognition(["a"], .9, 10., "ok"))["audio_status"],
                         "timeout_no_response")

    def test_short_prompt_and_custom_timeouts(self):
        for i, duration, expected in [(1, 8000, 8000), (2, 400, 400), (3, 20000, 10000)]:
            q = self.core.begin(req(str(i), duration))
            self.ns += 1_000_000_000
            self.assertEqual(self.core.wait_budget(q), expected)
            self.core.finish(q, Recognition())

    def test_estop_aborts_even_without_interrupt_flag(self):
        q = self.core.begin(req())
        self.core.enqueue(say())
        self.assertTrue(self.core.enqueue(say("停", estop=True)))
        self.assertEqual([x["text"] for x in self.core.pending], ["停"])
        self.assertIsNone(self.core.finish(q, Recognition()))
        self.assertEqual(self.core.wait_budget(q), 0)

    def test_queue_replace_cancel(self):
        self.assertFalse(self.core.enqueue(say("1")))
        self.assertFalse(self.core.enqueue(say("2")))
        self.assertEqual(len(self.core.pending), 2)
        self.assertTrue(self.core.enqueue(say("3", replace=True)))
        self.assertEqual(self.core.pending[0]["text"], "3")
        self.assertEqual(len(self.core.pending), 1)
        self.assertTrue(self.core.enqueue(say("", cancel=True)))
        self.assertFalse(self.core.pending)
        self.assertEqual(self.core.generation, 2)

    def test_commander(self):
        m = self.core.commander(Recognition(["暂停"], .6, 6., "ok", "mock"), True)
        self.assertIsNone(m["target_id"])
        self.assertTrue(m["is_barge_in"])
        self.assertEqual(m["source_role"], "commander")
