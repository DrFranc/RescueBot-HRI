"""Contract and safety checks for M5's offline behavior."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host_app" / "m5_brain"))
from brain import Brain, Zones, contract  # noqa: E402


class NoCloud:
    def choose(self, text, zones):
        return None


class FixedCloud:
    def __init__(self, action, params):
        self.action, self.params = action, params

    def choose(self, text, zones):
        return {"action": self.action, "params": self.params}


class BrainSafetyTests(unittest.TestCase):
    def setUp(self):
        self.brain = Brain(cloud=NoCloud())

    def test_offline_navigation_uses_zone_ids(self):
        packet = self.brain.command("去东侧A区")
        self.assertEqual((packet["action"], packet["params"]),
                         ("navigate_to", {"zone_id": "zone_A"}))
        self.assertTrue(packet["validated"])
        contract.validate("/hri/task_cmd", packet)

    def test_patrol_with_return_clause(self):
        packet = self.brain.command("巡检A区和B区，完成后返航")
        self.assertEqual(packet["action"], "start_patrol")
        self.assertEqual(packet["params"], {"zones": ["zone_A", "zone_B"], "return_after": True})

    def test_sop_reply_cites_public_source(self):
        packet = self.brain.command("被困废墟如何敲击求救，给出SOP")
        self.assertEqual(packet["action"], "query_sop")
        self.assertIn("仅供辅助参考", packet["reply_text"])
        self.assertTrue(any("https://" in citation for citation in packet["sop_citations"]))

    def test_last_target_uses_verified_waypoint(self):
        self.brain.targets["V01"] = {"map_xy": [2.6, 1.1]}
        self.brain.last_target = "V01"
        packet = self.brain.command("去刚才发现人员的位置")
        self.assertEqual(packet["params"], {"zone_id": "zone_A"})
        self.assertTrue(packet["validated"])

    def test_out_of_bounds_is_rejected_even_if_cloud_proposes_it(self):
        self.brain.cloud = FixedCloud("navigate_to", {"goal_xy": [999, 0]})
        packet = self.brain.command("去那里")
        self.assertEqual(packet["action"], "reject")
        self.assertFalse(packet["validated"])

    def test_zones_are_reloaded_after_m1_update(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "zones.json"
            data = json.loads((ROOT / "interfaces" / "zones.json").read_text(encoding="utf-8"))
            path.write_text(json.dumps(data), encoding="utf-8")
            self.brain.zones = Zones(path)
            original = data["zones"]["zone_A"]["waypoints"][0]
            self.brain.cloud = FixedCloud("navigate_to", {"goal_xy": [original["x"], original["y"]]})
            self.assertTrue(self.brain.command("去坐标")["validated"])
            data["zones"]["zone_A"]["waypoints"][0]["x"] = original["x"] - 0.1
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertFalse(self.brain.command("去坐标")["validated"])

    def test_victim_cannot_trigger_motion_and_stale_session_is_ignored(self):
        self.brain.register_inquiry("vic-V01-01", "V01")
        msg = {"schema_version": "1.0", "session_id": "old", "source_role": "victim_sim",
               "target_id": "V01", "text": "带我去A区", "confidence": 0.9,
               "is_final": True, "is_barge_in": False, "audio_status": "ok", "ts_ms": 1}
        self.assertIsNone(self.brain.handle_asr(msg))
        msg["session_id"] = "vic-V01-01"
        result = self.brain.handle_asr(msg)
        self.assertEqual(result["action"], "update_victim_record")
        self.assertEqual(result["trace_id"], "vic-V01-01")

    def test_nonfinal_and_no_response(self):
        self.brain.register_inquiry("vic-V01-01", "V01")
        msg = {"schema_version": "1.0", "session_id": "vic-V01-01", "source_role": "victim_sim",
               "target_id": "V01", "text": "救命", "confidence": 0.9,
               "is_final": False, "is_barge_in": False, "audio_status": "ok", "ts_ms": 1}
        self.assertIsNone(self.brain.handle_asr(msg))
        msg.update(is_final=True, audio_status="low_snr_rejected")
        result = self.brain.handle_asr(msg)
        self.assertEqual(result["params"]["clues"], [])
        self.assertEqual(result["params"]["interaction_state"], "no_response")


if __name__ == "__main__":
    unittest.main()
