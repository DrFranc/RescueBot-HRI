"""Build contract events and suppress repeated observations of each marker."""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
import uuid

from .perception import TARGETS, camera_point, transform_point


@dataclass
class Track:
    hits: int = 0
    stamp: int = -1
    last_xy: tuple | None = None
    published_xy: tuple | None = None
    published_state: tuple | None = None


def observations(markers, depth, info, min_score):
    """Find one observation per known ID. Keep the strongest decoding in a frame."""
    found = {}
    for marker in sorted(markers, key=lambda candidate: candidate.score, reverse=True):
        if marker.marker_id not in TARGETS or marker.marker_id in found:
            continue
        point = camera_point(depth, info, marker.center)
        if point is None:
            reason = 'invalid_depth'
        elif marker.score < min_score:
            reason = 'low_confidence'
        else:
            reason = None
        found[marker.marker_id] = marker, point, reason
    return found.values()


def located(point, reason, transform):
    if reason is not None:
        return None, reason
    mapped = transform_point(point, transform) if transform is not None else None
    return (mapped, None) if mapped is not None else (None, 'tf_missing')


class EventTracker:
    def __init__(self, radius_m=0.35, min_hits=2, max_gap_ns=1_000_000_000):
        if not math.isfinite(radius_m) or radius_m <= 0 or min_hits < 1 or max_gap_ns <= 0:
            raise ValueError('tracking radius, minimum hits and maximum gap must be positive')
        self.radius = radius_m
        self.min_hits = min_hits
        self.max_gap = max_gap_ns
        self.tracks = {}

    def accept(self, marker, stamp, map_point, reason, image, evidence):
        track = self.tracks.setdefault(marker.marker_id, Track())
        if stamp <= track.stamp:
            return None
        gap = stamp - track.stamp
        track.stamp = stamp

        xy = tuple(map(float, map_point[:2])) if map_point is not None else None
        if reason is None:
            consecutive = (track.last_xy is not None and gap <= self.max_gap
                           and math.dist(xy, track.last_xy) <= self.radius)
            track.hits = track.hits + 1 if consecutive else 1
            track.last_xy = xy
            if track.hits < self.min_hits:
                return None
            state = ('confirmed', None)
            if track.published_state == state and math.dist(xy, track.published_xy) <= self.radius:
                return None
        else:
            track.hits = 0
            track.last_xy = None
            state = ('needs_review', reason)
            if track.published_state == state:
                return None

        target_id, class_id, audio_id = TARGETS[marker.marker_id]
        event = {
            'schema_version': '1.0', 'event_id': str(uuid.uuid4()), 'target_id': target_id,
            'class_id': class_id, 'status': state[0], 'review_reason': state[1], 'map_xy': xy,
            'score': round(marker.score, 4), 'pose_cue': 'unknown',
            'victim_audio_id': audio_id, 'interaction_state': 'unvisited',
            'ts_ms': time.time_ns() // 1_000_000,
        }
        event['evidence_path'] = evidence.save(image, marker, event)
        track.published_xy = xy
        track.published_state = state
        return event
