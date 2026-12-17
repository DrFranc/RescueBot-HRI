"""Check the published aggregate, never requiring local recordings in CI."""
import csv
from collections import Counter
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent


def rows(name):
    with (HERE/"results"/name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class ContinuousEvidence(unittest.TestCase):
    def test_priority_and_censoring(self):
        doc = (HERE/"EVIDENCE.md").read_text(encoding="utf8")
        self.assertLess(doc.index("### 连续回放"), doc.index("窗口受句间隔限制，800 ms 档以删失为主，不用于判断漏检"))
        self.assertIn("B19 和 B20", doc)
        self.assertIn("B18", doc)

    def test_no_lost_segments_or_silent_reordering(self):
        before = rows("B_continuous.csv")
        after = rows("B_continuous_actions.csv")
        self.assertEqual(before, [{k:r[k] for k in before[0]} for r in after])
        self.assertEqual(Counter(r["setting"] for r in after), {"300":24, "800":20})
        for ms, split in [("300",{"B08","B10","B13","B20"}),("800",{"B08"})]:
            group = [r for r in after if r["setting"] == ms]
            counts = Counter(k for r in group for k in r["overlaps"].split())
            self.assertEqual(set(counts), {f"B{i:02}" for i in range(1,21)})
            self.assertEqual({k for k,v in counts.items() if v==2},split)
            self.assertTrue(all(r["action"] and r["reference"] for r in group))
            self.assertEqual([r["overlaps"] for r in group if " " in r["overlaps"]], ["B19 B20"] if ms=="800" else [])
        self.assertTrue(all(r["action"]=="reject" for r in after if r["status"]!="ok"))
        self.assertFalse({"raw_text","transcript","text"} & after[0].keys())

    def test_b04_measured_buffers(self):
        data = [r for r in rows("B_continuous_actions.csv") if r["overlaps"]=="B04"]
        self.assertEqual([(r["onset_ms"],r["end_ms"]) for r in data], [("15150","18320")]*2)
        for r in data:
            gap = float(r["raw_end_ms"])-float(r["raw_start_ms"])-3170
            self.assertEqual(gap*16,int(r["outside_samples"]))
            self.assertEqual(float(r["snr_db"])>=3, r["status"]=="ok")

    def test_threshold_documentation(self):
        for name in ("EVIDENCE.md","README.md"):
            with self.subTest(name=name):
                self.assertTrue("模拟模式检查的是 11000 ms 硬预算，10500 ms 是真实声卡的验收线。" in (HERE/name).read_text(encoding="utf8"))
