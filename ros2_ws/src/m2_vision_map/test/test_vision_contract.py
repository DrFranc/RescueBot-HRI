import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np


PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
sys.path.insert(0, str(PACKAGE.parents[2] / 'interfaces'))

from m2_vision_map.events import EventTracker, located, observations
from m2_vision_map.perception import DETECTIONS_TOPIC, EvidenceStore, Marker, camera_point, transform_point
from validate_contract import validate


class VisionContractTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.evidence = EvidenceStore(self.root)
        self.image = np.zeros((12, 12, 3), dtype=np.uint8)
        self.marker = Marker(1, np.array([[3, 3], [8, 3], [8, 8], [3, 8]]), (5.0, 6.0), 1.0)
        self.info = SimpleNamespace(k=[4., 0., 3., 0., 5., 4., 0., 0., 1.], d=[])
        self.depth = np.full((12, 12), 2.0)
        self.transform = SimpleNamespace(
            translation=SimpleNamespace(x=3., y=4., z=0.),
            rotation=SimpleNamespace(x=0., y=0., z=2**-0.5, w=2**-0.5),
        )

    def assert_event(self, event, status, reason, xy):
        wire = json.loads(json.dumps(event, allow_nan=False))
        validate(DETECTIONS_TOPIC, wire)
        self.assertEqual(wire['status'], status)
        self.assertEqual(wire['review_reason'], reason)
        self.assertEqual(wire['map_xy'], xy)
        self.assertTrue((self.root / wire['evidence_path']).is_file())

    def test_projection_uses_optical_convention_and_rotation(self):
        point = camera_point(self.depth, self.info, self.marker.center)
        np.testing.assert_allclose(point, (1., .8, 2.))
        np.testing.assert_allclose(transform_point(point, self.transform), (2.2, 5., 2.))

    def test_invalid_depth_never_emits_map_coordinate(self):
        for value in (np.nan, np.inf, 0., 9.):
            with self.subTest(depth=value):
                [(marker, point, reason)] = observations([self.marker], np.full_like(self.depth, value),
                                                         self.info, .6)
                mapped, reason = located(point, reason, self.transform)
                event = EventTracker().accept(marker, 1, mapped, reason, self.image, self.evidence)
                self.assert_event(event, 'needs_review', 'invalid_depth', None)

    def test_missing_tf_and_low_score_never_emit_map_coordinate(self):
        for score, expected in ((1., 'tf_missing'), (.35, 'low_confidence')):
            with self.subTest(score=score):
                marker = Marker(10, self.marker.corners, self.marker.center, score)
                [(marker, point, reason)] = observations([marker], self.depth, self.info, .6)
                mapped, reason = located(point, reason, None)
                event = EventTracker().accept(marker, 1, mapped, reason, self.image, self.evidence)
                self.assert_event(event, 'needs_review', expected, None)
                self.assertIsNone(event['victim_audio_id'])

    def test_persistence_dedup_and_recovery(self):
        tracker = EventTracker()

        def observe(stamp, xy=None, reason=None):
            return tracker.accept(self.marker, stamp, xy, reason, self.image, self.evidence)

        self.assertIsNone(observe(1, (1., 2.)))
        self.assertIsNone(observe(1, (1., 2.)))
        confirmed = observe(2, (1., 2.))
        self.assert_event(confirmed, 'confirmed', None, [1., 2.])
        self.assertEqual(confirmed['victim_audio_id'], 'V01')
        self.assertIsNone(observe(3, (1.1, 2.)))
        self.assertIsNone(observe(4, (2., 2.)))
        self.assert_event(observe(5, (2.1, 2.)), 'confirmed', None, [2.1, 2.])
        self.assert_event(observe(6, reason='tf_missing'), 'needs_review', 'tf_missing', None)
        self.assertIsNone(observe(7, reason='tf_missing'))
        self.assertIsNone(observe(8, (2.1, 2.)))
        self.assert_event(observe(9, (2.1, 2.)), 'confirmed', None, [2.1, 2.])


if __name__ == '__main__':
    unittest.main()
