"""Calibrated ArUco observations for the kinematic industrial park.

Inputs are camera pixels, the robot's observed ENU pose and simulation time.
No incident registry or target coordinates are accessible here. The dimensions
below correspond to park._camera, park._sign and the border of park_tag*.png.
"""
from collections import defaultdict, deque
from math import cos, sin, tan, dist, isfinite, hypot, sqrt

import cv2
import numpy as np


FACE_SIDE = .85 * 240 / 300  # ArUco corners are on the black square, not its white backing.
TOP_SIDE = 1.15 * 240 / 300
HALF = FACE_SIDE / 2
FACE = np.array([[-HALF, HALF, 0], [HALF, HALF, 0],
                 [HALF, -HALF, 0], [-HALF, -HALF, 0]], dtype=np.float64)
MAX_POSE_GAP = .12


class Detector:
    """ArUco detector shared by Ubuntu OpenCV 4.5 and newer test builds."""
    def __init__(self):
        aruco = cv2.aruco
        if hasattr(aruco, 'ArucoDetector'):
            dictionary = aruco.getPredefinedDictionary(aruco.DICT_4X4_50)
            params = aruco.DetectorParameters()
            params.adaptiveThreshWinSizeMax = 53
            self.detect = aruco.ArucoDetector(dictionary, params).detectMarkers
        else:
            dictionary = aruco.Dictionary_get(aruco.DICT_4X4_50)
            params = aruco.DetectorParameters_create()
            params.adaptiveThreshWinSizeMax = 53
            self.detect = lambda image: aruco.detectMarkers(image, dictionary, parameters=params)

    def find(self, gray, air):
        corners, ids, _ = self.detect(gray)
        if not air and ids is None:
            # A close-up border can exceed the adaptive threshold window.
            small = cv2.resize(gray, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
            corners, ids, _ = self.detect(small)
            if ids is None and np.std(small) > 12:
                corners, ids, _ = self.detect(cv2.threshold(small, 94, 255, cv2.THRESH_BINARY)[1])
            if ids is not None:
                corners = [pt * 2 + .5 for pt in corners]
        result = {}
        if ids is not None:
            for tag, corner in zip(ids.flatten(), corners):
                pts = np.ascontiguousarray(corner, dtype=np.float32).reshape(4, 2)
                if abs(cv2.contourArea(pts)) < 40:
                    continue
                refined = cv2.cornerSubPix(gray, pts.copy(), (2, 2), (-1, -1),
                                           (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 15, .02))
                if np.max(np.abs(refined-pts)) < 2.5:
                    pts = refined
                result[int(tag)] = pts
        return result


class PoseHistory:
    """Nearest-time match for 20 Hz *unstamped* Gazebo ModelStates.

    Estimate each state stamp from the latest /clock or timestamped sensor
    callback, advancing only over a short bounded gap. State jumps are discrete
    (set_entity_state), so interpolating position through them is inappropriate.
    pose_dt_s is an association residual, not a hardware synchronization claim.
    """
    def __init__(self):
        self.history = defaultdict(lambda: deque(maxlen=48))
        self.anchor = None

    def sync(self, stamp, wall):
        if isfinite(stamp) and (self.anchor is None or stamp > self.anchor[0]):
            self.anchor = (stamp, wall)

    def add(self, name, pose, wall):
        if not self.anchor:
            return
        stamp, received = self.anchor
        elapsed = wall - received
        if 0 <= elapsed <= MAX_POSE_GAP:
            self.history[name].append((stamp + elapsed, pose))

    def get(self, name, stamp):
        if not self.history[name] or not isfinite(stamp):
            return None, None
        ts, pose = min(reversed(self.history[name]), key=lambda pair: abs(pair[0] - stamp))
        residual = abs(ts - stamp)
        return (pose if residual <= MAX_POSE_GAP else None), residual


def estimate(dev, corners, shape, pose, pose_dt_s, plane=1.18):
    """Return a raw detection with quality diagnostics, including failures."""
    air = dev == 'uav'
    obs = dict(method='projection' if air else 'solvePnP', raw_xy=None, xy=None,
               count=0, spread_m=None, reproj_px=None, pose_dt_s=None, reason='')

    def reject(reason):
        obs['reason'] = reason
        return obs

    if pose_dt_s is not None and isfinite(pose_dt_s):
        obs['pose_dt_s'] = round(float(pose_dt_s), 5)
    if (pose is None or obs['pose_dt_s'] is None or not 0 <= pose_dt_s <= MAX_POSE_GAP
            or len(pose) != 4 or not all(isfinite(v) for v in pose)):
        return reject('位姿不同步')
    x, y, z, yaw = pose
    h, w = shape[:2]
    pts = np.asarray(corners, dtype=np.float64).reshape(-1, 2)
    if (pts.shape != (4, 2) or not np.isfinite(pts).all()
            or (pts < 1).any() or (pts >= (w-1, h-1)).any()
            or not cv2.isContourConvex(pts.astype(np.float32))):
        return reject('角点不完整')
    sides = np.linalg.norm(np.roll(pts, 1, axis=0) - pts, axis=1)
    if sides.min() < 5:
        return reject('角点间距不足')
    # Gazebo's horizontal FOV and square pixels, with centre-of-pixel convention.
    f = w / (2 * tan((1.38 if air else 1.35) / 2))
    cx, cy = (w-1)/2, (h-1)/2
    if air:
        depth = z - .16 - plane
        if depth <= .06:
            return reject('低于顶牌平面')
        expected = TOP_SIDE * f / depth
        if np.max(np.abs(sides - expected)) > max(2.5, expected * .18):
            return reject('顶牌尺度异常')
        # Pitch +pi/2 maps right to -body Y and down to -body X.
        u, v = pts.mean(axis=0)
        forward, left = (cy - v) * depth / f, (cx - u) * depth / f
    else:
        K = np.array([[f, 0., cx], [0., f, cy], [0., 0., 1.]])
        try:
            ok, rotation, translation = cv2.solvePnP(
                FACE, pts, K, None, flags=cv2.SOLVEPNP_ITERATIVE)
            if not ok or not np.isfinite(translation).all() or not np.isfinite(rotation).all():
                return reject('平面位姿求解失败')
            reproj = cv2.projectPoints(FACE, rotation, translation, K, None)[0].reshape(4, 2)
        except cv2.error:
            return reject('平面位姿求解失败')
        err = sqrt(float(np.square(reproj-pts).sum()) / 4)
        if not isfinite(err) or err > 2.:
            return reject('重投影误差过大')
        obs['reproj_px'] = round(err, 4)
        right, down, depth = translation.ravel()
        if depth <= .06 or abs(z + .74 - down - .73) > .18:
            return reject('正面标记深度或高度异常')
        forward, left = .34 + depth, -right
        if hypot(forward, left) > 8.:
            return reject('超出地面有效观测距离')
    wx = float(x + forward*cos(yaw) - left*sin(yaw))
    wy = float(y + forward*sin(yaw) + left*cos(yaw))
    if not (-24.25 <= wx <= 24.25 and -19.25 <= wy <= 19.25):
        return reject('估计落在园区外')
    obs.update(raw_xy=[wx, wy], range_m=round(float(hypot(forward, left)), 3))
    return obs


class Tracker:
    """Short static-target tracks, shared by aircraft and ground vehicles."""
    def __init__(self):
        self.samples = defaultdict(lambda: deque(maxlen=16))
        self.latest = {}

    def observe(self, dev, tag, ts, corners, shape, pose, pose_dt_s):
        from park import fire_height
        plane=fire_height(tag) if 45<=tag<=49 else 1.18
        obs = estimate(dev, corners, shape, pose, pose_dt_s, plane)
        if obs['raw_xy'] is None:
            return obs
        if not isfinite(ts) or ts <= self.latest.get((dev, tag), -1):
            obs['reason'] = '重复或过期图像'
            return obs
        self.latest[dev, tag] = ts
        # Near ground observations are less sensitive to angular quantization.
        weight = 1. if dev == 'uav' else 1. / (1. + obs['reproj_px']) * min(
            3., (4. / max(.1, obs['range_m']))**2)
        history = self.samples[tag]
        history.append((ts, obs['raw_xy'], weight))
        # Ignore samples more than 12 sim seconds behind the newest frame.
        cutoff = max(s[0] for s in history) - 12.
        samples = [s for s in history if s[0] >= cutoff]
        # Select the largest mutually local group before averaging. New, isolated
        # points do not inherit an old valid coordinate. A bad first observation
        # can be displaced by two consistent subsequent measurements.
        center = max(samples, key=lambda s: sum(
            dist(s[1], other[1]) <= .65 for other in samples))[1]
        if ts < cutoff or dist(obs['raw_xy'], center) > .65:
            obs['reason'] = '与历史观测不一致'
            return obs
        inliers = [s for s in samples if dist(s[1], center) <= .65]
        total = sum(w for _, _, w in inliers)
        xy = [float(sum(p[i]*w for _, p, w in inliers)/total) for i in range(2)]
        spread = sqrt(sum(w*dist(p, xy)**2 for _, p, w in inliers)/total)
        obs.update(xy=xy, count=len(inliers), spread_m=round(spread, 4))
        return obs
