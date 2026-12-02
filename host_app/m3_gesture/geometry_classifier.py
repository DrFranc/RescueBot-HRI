"""Unvalidated geometric baseline using 21 normalized hand landmarks.

Returns a label only, not a probability.
Thumb Up/Down assumes an upright camera and uses image vertical direction.
"""
import math


def point(landmarks, index, width, height):
    p = landmarks[index]
    return (p.x * width, p.y * height, p.z * width)


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def angle(a, b, c):
    u = tuple(x - y for x, y in zip(a, b))
    v = tuple(x - y for x, y in zip(c, b))
    denominator = distance(a, b) * distance(c, b)
    if denominator < 1e-9:
        return None
    cosine = sum(x * y for x, y in zip(u, v)) / denominator
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def classify_geometry(landmarks, width=640, height=480):
    if not landmarks:
        return "None"
    if len(landmarks) != 21:
        raise ValueError("Expected 21 hand landmarks")
    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive")

    pts = [point(landmarks, i, width, height) for i in range(21)]
    if not all(math.isfinite(value) for p in pts for value in p):
        raise ValueError("Landmarks must be finite")
    palm_size = distance(pts[0], pts[9])
    if palm_size < 1e-6:
        return "None"

    extended = []
    folded = []
    for mcp, pip, dip, tip in [
        (5, 6, 7, 8), (9, 10, 11, 12),
        (13, 14, 15, 16), (17, 18, 19, 20),
    ]:
        pip_angle = angle(pts[mcp], pts[pip], pts[dip])
        dip_angle = angle(pts[pip], pts[dip], pts[tip])
        if pip_angle is None or dip_angle is None:
            return "None"
        extended.append(
            pip_angle >= 160 and dip_angle >= 150
            and distance(pts[tip], pts[0]) > distance(pts[pip], pts[0])
        )
        folded.append(
            pip_angle <= 130
            or distance(pts[tip], pts[0]) < distance(pts[pip], pts[0])
        )

    thumb_angle = angle(pts[2], pts[3], pts[4])
    if thumb_angle is None:
        return "None"
    thumb_extended = (
        thumb_angle >= 150
        and distance(pts[4], pts[5]) > 0.65 * palm_size
    )
    thumb_folded = distance(pts[4], pts[9]) < 0.85 * palm_size

    if all(extended) and thumb_extended:
        return "Open_Palm"
    if extended[0] and extended[1] and folded[2] and folded[3]:
        return "Victory"
    if all(folded) and thumb_extended:
        dx = pts[4][0] - pts[2][0]
        dy = pts[4][1] - pts[2][1]
        if abs(dy) >= 0.35 * palm_size and abs(dy) > abs(dx):
            return "Thumb_Up" if dy < 0 else "Thumb_Down"
    if all(folded) and thumb_folded:
        return "Closed_Fist"
    return "None"
