"""Validate the upstream mock fixtures used in M4 dry runs."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interfaces.mock_publisher import make_messages
from interfaces.validate_contract import validate


class MockInputs(unittest.TestCase):
    def test_fixtures(self):
        topics = ["/hri/tts_text", "/hri/victim_audio_req", "/hri/asr_text"]
        fixtures = dict(make_messages(topics))
        self.assertEqual(set(fixtures), set(topics))
        for topic, message in fixtures.items():
            validate(topic, message)
        self.assertGreater(fixtures[topics[1]]["timeout_ms"], 0)
        self.assertFalse(fixtures[topics[2]]["is_final"])
