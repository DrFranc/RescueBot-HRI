"""Image decoding, marker detection and calibrated RGB-D localization."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os

import cv2
import numpy as np


CAMERA_TOPICS = ('/camera/image_raw', '/camera/depth/image_raw', '/camera/camera_info')
OPTICAL_FRAME = 'camera_optical_frame'
MAP_FRAME = 'map'
DETECTIONS_TOPIC = '/hazard/detections'

# M1 assigns hazard IDs, but does not assign them fire/chemical/collapse classes.
TARGETS = {
    1: ('V01', 'victim_marker', 'V01'),
    2: ('V02', 'victim_marker', 'V02'),
    10: ('H01', 'unknown', None),
    11: ('H02', 'unknown', None),
}


@dataclass(frozen=True)
class Marker:
    marker_id: int
    corners: np.ndarray
    center: tuple[float, float]
    score: float


def stamp_ns(header):
    return header.stamp.sec * 1_000_000_000 + header.stamp.nanosec


def image_array(message, dtype, channels=1):
    width, height, step = message.width, message.height, message.step
    pixel_bytes = channels * dtype.itemsize
    if min(width, height) <= 0 or step < width * pixel_bytes or len(message.data) != height * step:
        raise ValueError('invalid ROS image dimensions, step or data length')
    shape = (height, width, channels) if channels > 1 else (height, width)
    strides = (step, pixel_bytes, dtype.itemsize) if channels > 1 else (step, pixel_bytes)
    return np.ndarray(shape, dtype=dtype, buffer=bytes(message.data), strides=strides)


def color_image(message):
    conversions = {
        'rgb8': (3, cv2.COLOR_RGB2BGR), 'bgr8': (3, None),
        'rgba8': (4, cv2.COLOR_RGBA2BGR), 'bgra8': (4, cv2.COLOR_BGRA2BGR),
        'mono8': (1, cv2.COLOR_GRAY2BGR),
    }
    if message.encoding not in conversions:
        raise ValueError(f'unsupported RGB encoding {message.encoding}')
    channels, conversion = conversions[message.encoding]
    image = image_array(message, np.dtype('u1'), channels)
    return image if conversion is None else cv2.cvtColor(image, conversion)


def aligned_depth(rgb_message, depth_message, info):
    """Return None for unsupported depth or an unregistered camera triplet."""
    if depth_message.encoding != '32FC1' or any(
        msg.header.frame_id != OPTICAL_FRAME for msg in (rgb_message, depth_message, info)
    ):
        return None
    size = rgb_message.width, rgb_message.height
    if (info.width, info.height) != size or (depth_message.width, depth_message.height) != size:
        return None
    dtype = np.dtype('>f4' if depth_message.is_bigendian else '<f4')
    try:
        return image_array(depth_message, dtype)
    except ValueError:
        return None


class MarkerDetector:
    def __init__(self, width=640):
        self.width = width
        self.dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        if hasattr(cv2.aruco, 'ArucoDetector'):
            self.parameters = cv2.aruco.DetectorParameters()
            self.parameters.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
            self.detector = cv2.aruco.ArucoDetector(self.dictionary, self.parameters)
        else:
            self.parameters = cv2.aruco.DetectorParameters_create()
            self.parameters.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
            self.detector = None

    def detect(self, image):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape
        if width > self.width:
            gray = cv2.resize(gray, (self.width, round(height * self.width / width)),
                              interpolation=cv2.INTER_AREA)
        if self.detector is None:
            corners, ids, _ = cv2.aruco.detectMarkers(gray, self.dictionary, parameters=self.parameters)
        else:
            corners, ids, _ = self.detector.detectMarkers(gray)
        if ids is None:
            return []

        scale = np.array([width / gray.shape[1], height / gray.shape[0]], dtype=np.float32)
        unit_square = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
        markers = []
        for marker_id, quad in zip(ids.ravel(), corners):
            quad = quad.reshape(4, 2)
            side = np.linalg.norm(quad - np.roll(quad, 1, axis=0), axis=1).min()
            # ArUco supplies a decoded ID, not a probability. Score the shortest edge
            # against 18 detector pixels (three pixels per module including the border).
            score = min(1.0, float(side) / 18.0)
            native = quad * scale
            homography = cv2.getPerspectiveTransform(unit_square, native)
            center = cv2.perspectiveTransform(np.array([[[0.5, 0.5]]], np.float32), homography)[0, 0]
            markers.append(Marker(int(marker_id), native, tuple(map(float, center)), score))
        return markers


def camera_point(depth, info, center, min_depth=0.10, max_depth=8.0):
    if depth is None or not np.isfinite(center).all():
        return None
    u, v = center
    row, col = round(v), round(u)
    height, width = depth.shape
    if not (0 <= row < height and 0 <= col < width):
        return None
    patch = depth[max(0, row - 2):row + 3, max(0, col - 2):col + 3]
    valid = patch[np.isfinite(patch) & (min_depth <= patch) & (patch <= max_depth)]
    if valid.size <= patch.size / 2:
        return None
    intrinsics = np.asarray(info.k, dtype=float).reshape(3, 3)
    if not np.isfinite(intrinsics).all() or min(intrinsics[0, 0], intrinsics[1, 1]) <= 0:
        return None
    distortion = np.asarray(info.d, dtype=float)
    if not np.isfinite(distortion).all():
        return None
    if distortion.any():
        if info.distortion_model not in {'plumb_bob', 'rational_polynomial'}:
            return None
        x, y = cv2.undistortPoints(np.array([[[u, v]]]), intrinsics, distortion)[0, 0]
    else:
        x = (u - intrinsics[0, 2]) / intrinsics[0, 0]
        y = (v - intrinsics[1, 2]) / intrinsics[1, 1]
    z = float(np.median(valid))
    return np.array([x * z, y * z, z], dtype=float)


def transform_point(point, transform):
    """Apply a geometry_msgs Transform to one point."""
    q, t = transform.rotation, transform.translation
    vector = np.array([q.x, q.y, q.z])
    norm = np.linalg.norm([q.x, q.y, q.z, q.w])
    offset = np.array([t.x, t.y, t.z])
    if not np.isfinite(norm) or norm < 1e-12 or not np.isfinite(offset).all():
        return None
    vector /= norm
    cross = 2 * np.cross(vector, point)
    result = point + q.w / norm * cross + np.cross(vector, cross) + offset
    return result if np.isfinite(result).all() else None


def asset_root(override=''):
    default = 'C:/rescuebot_assets' if os.name == 'nt' else '/mnt/c/rescuebot_assets'
    root = Path(override or os.environ.get('RESCUEBOT_ASSETS_DIR', default)).resolve()
    if not str(root).isascii():
        raise ValueError('RESCUEBOT_ASSETS_DIR must be an ASCII path')
    return root


class EvidenceStore:
    def __init__(self, root, directory='evidence'):
        self.root = root
        self.directory = root / directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, image, marker, event):
        canvas = image.copy()
        quad = np.rint(marker.corners).astype(np.int32)
        cv2.polylines(canvas, [quad], True, (0, 220, 255), 2)
        name = f"{event['target_id']}_{event['event_id']}.jpg"
        path = self.directory / name
        ok, jpeg = cv2.imencode('.jpg', canvas, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise OSError(f'could not encode {name}')
        with path.open('xb') as output:
            output.write(jpeg.tobytes())
        return path.relative_to(self.root).as_posix()
