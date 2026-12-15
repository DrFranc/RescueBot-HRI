import unittest
from common import lines
from run_tts_bench import abba


class OrderTest(unittest.TestCase):
    def test_balanced_order(self):
        rows=list(abba(lines("C.csv")))
        self.assertEqual([m for m,r,k in rows],["whole","split","split","whole"]*30)
        self.assertEqual(len({(m,r["id"],k) for m,r,k in rows}),120)
        self.assertEqual([(r,k) for m,r,k in rows if m=="whole"],
                         [(r,k) for m,r,k in rows if m=="split"])
