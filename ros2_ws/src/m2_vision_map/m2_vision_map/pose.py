"""Appearance-only pose cues for the independent MediaPipe experiment."""

import math

import numpy as np


def pose_cue(landmarks, width, height, min_visibility=0.55):
    if not landmarks:
        return 'unknown'
    coordinates = np.array([(p.x * width, p.y * height) for p in landmarks], dtype=float)
    valid = np.array([p.visibility >= min_visibility and 0 <= p.x <= 1 and 0 <= p.y <= 1
                      for p in landmarks])
    if not valid[[11, 12, 23, 24]].all():
        return 'unknown'
    shoulder = coordinates[[11, 12]].mean(axis=0)
    hip = coordinates[[23, 24]].mean(axis=0)
    dx, dy = hip - shoulder
    if math.hypot(dx, dy) < 0.04 * min(width, height):
        return 'unknown'
    tilt = math.degrees(math.atan2(abs(dx), abs(dy)))
    if tilt >= 65:
        return 'fallen'
    if tilt > 35 or dy <= 0:
        return 'unknown'

    knee_angles = []
    for indices in ([23, 25, 27], [24, 26, 28]):
        if valid[indices].all():
            hip, knee, ankle = coordinates[indices]
            upper, lower = hip - knee, ankle - knee
            norm = np.linalg.norm(upper) * np.linalg.norm(lower)
            if norm > 1e-6:
                knee_angles.append(math.degrees(math.acos(np.clip((upper @ lower) / norm, -1, 1))))
    if len(knee_angles) < 2:
        return 'unknown'
    if max(knee_angles) <= 125:
        return 'crouching'
    if min(knee_angles) >= 145:
        return 'standing'
    return 'unknown'
