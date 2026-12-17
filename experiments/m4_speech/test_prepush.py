"""Privacy regression checks with constructed data only, independent of private recordings."""
import unittest


class BranchPrivacy(unittest.TestCase):
    def test_latest_and_history_have_same_blockers(self):
        import prepush_audit as gate
        clean = "experiments/m4_speech/results/example.txt"
        cases = [(clean+".wav",b"", "forbidden-type"),
                 (clean+".safetensors",b"", "forbidden-type"),
                 (clean,b"x"*5_000_001, "oversize"),
                 (clean,("ghp_"+"A"*38).encode(),"secret"),
                 (clean,("sk-"+"x"*32).encode(),"secret"),
                 (clean,b"raw_text = 'demo'","transcript-field"),
                 (clean,"模拟识别输出样例".encode(),"speech-match"),
                 ("host_app/m4_speech/.env",b"","forbidden-type")]
        for path,data,why in cases:
            for history in [True,False]:
                with self.subTest(path=path,why=why,history=history):
                    findings,count = gate.inspect(path,data,{"模拟识别输出样例"},history)
                    self.assertIn(why,findings)

    def test_old_paths_counted_but_block_current_tree(self):
        import prepush_audit as gate
        example = ("/".join(("C:","Users","Example","demo"))+" ").encode()
        path="experiments/m4_speech/sample.txt"
        self.assertEqual(gate.inspect(path,example*2,set(),True),(set(),2))
        self.assertIn("user-directory",gate.inspect(path,example,set(),False)[0])
        self.assertEqual(gate.inspect(path,b"checked transcript fields",set(),True),(set(),0))

    def test_original_script_lines_cannot_hide_a_new_copy(self):
        from unittest.mock import patch
        from collections import Counter
        import prepush_audit as gate
        path="experiments/m4_speech/scripts/A.csv"
        with patch.object(gate,"original_lines",return_value=Counter(["original phrase"])):
            self.assertEqual(gate.unreviewed(path,"original phrase"),"")
            self.assertEqual(gate.unreviewed(path,"original phrase\noriginal phrase"),"original phrase")
            self.assertEqual(gate.unreviewed(path,"new phrase"),"new phrase")

    def test_removed_file_still_flagged(self):
        import prepush_audit as gate
        path="experiments/m4_speech/old.txt"
        snapshots=[("older",{path:"bad"}),("current",{path:"ok"})]
        problems,report=gate.examine(snapshots,{"bad":b"raw_text: 'mock'","ok":b"safe"},set())
        self.assertEqual(len(problems),1)
        self.assertTrue("older" in problems[0] and path in problems[0])
        self.assertEqual(report["commits"],2)
