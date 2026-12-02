#!/usr/bin/env python3
"""Measure live or replayed RGB-D, paired stamps, marker depth and TF."""
import argparse
from collections import Counter
import json
import statistics
import time

import cv2
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import OccupancyGrid, Odometry
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from rclpy.time import Time
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import CameraInfo, Image, LaserScan
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer, TransformException, TransformListener


OPTICAL = 'camera_optical_frame'
STATIC_EDGES = {
    ('base_footprint', 'base_link'), ('base_link', 'base_scan'),
    ('base_link', 'camera_link'), ('camera_link', OPTICAL),
}


def stamp_ns(header):
    return header.stamp.sec * 10**9 + header.stamp.nanosec


class StreamCheck(Node):
    def __init__(self):
        super().__init__('m1_stream_check')
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        if hasattr(cv2.aruco, 'ArucoDetector'):
            self.detect = cv2.aruco.ArucoDetector(dictionary).detectMarkers
        else:
            self.detect = lambda frame: cv2.aruco.detectMarkers(frame, dictionary)
        self.buffer = Buffer(node=self)
        self.listener = TransformListener(self.buffer, self)
        self.edges = set()
        self.dynamic_edges = set()
        self.topic_messages = Counter()
        self.frames = {}
        self.stamps = {}
        self.arrivals = {}
        self.marker_pixels = {}
        self.marker_counts = Counter()
        self.marker_depths = {}
        self.valid_depth_fractions = {}
        self.nonblack = 0
        self.flat_rgb = 0
        self.pending_depth = {}
        self.intrinsics = None
        latched = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(TFMessage, '/tf_static', self.static_tf,
                                 latched)
        self.create_subscription(TFMessage, '/tf', self.dynamic_tf, 100)
        self.create_subscription(Image, '/camera/image_raw', self.rgb, qos_profile_sensor_data)
        self.create_subscription(Image, '/camera/depth/image_raw', self.depth,
                                 qos_profile_sensor_data)
        self.create_subscription(CameraInfo, '/camera/camera_info', self.info,
                                 qos_profile_sensor_data)
        self.create_subscription(PoseStamped, '/robot_pose', self.pose, 10)
        for topic, message_type, qos in (
            ('/clock', Clock, qos_profile_sensor_data), ('/map', OccupancyGrid, latched),
            ('/scan', LaserScan, qos_profile_sensor_data), ('/odom', Odometry, qos_profile_sensor_data),
        ):
            self.create_subscription(message_type, topic,
                                     lambda _message, name=topic: self.count(name), qos)

    def count(self, name):
        self.topic_messages[name] += 1

    def static_tf(self, message):
        self.count('/tf_static')
        self.edges.update((tf.header.frame_id, tf.child_frame_id) for tf in message.transforms)

    def dynamic_tf(self, message):
        self.count('/tf')
        self.dynamic_edges.update((tf.header.frame_id, tf.child_frame_id)
                                  for tf in message.transforms)

    def note(self, stream, message):
        self.frames.setdefault(stream, Counter())[message.header.frame_id] += 1
        stamp = stamp_ns(message.header)
        self.stamps.setdefault(stream, []).append(stamp)
        self.arrivals.setdefault(stream, []).append(time.monotonic())
        return stamp

    def rgb(self, message):
        stamp = self.note('rgb', message)
        if message.encoding not in ('rgb8', 'bgr8'):
            raise ValueError(f'Unexpected RGB encoding {message.encoding}')
        rows = np.frombuffer(message.data, dtype=np.uint8).reshape(message.height, message.step)
        frame = rows[:, :message.width * 3].reshape(message.height, message.width, 3)
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY if message.encoding == 'rgb8'
                            else cv2.COLOR_BGR2GRAY)
        self.nonblack += bool(gray.max())
        self.flat_rgb += int(gray.max() == gray.min())
        corners, ids, _ = self.detect(gray)
        if ids is not None:
            pixels = [(int(identifier), *np.mean(corner[0], axis=0).astype(int))
                      for corner, identifier in zip(corners, ids.flatten())]
            self.marker_pixels[stamp] = pixels
            self.marker_counts.update(identifier for identifier, _, _ in pixels)
            if stamp in self.pending_depth:
                self.sample_markers(stamp, self.pending_depth.pop(stamp))

    def depth(self, message):
        stamp = self.note('depth', message)
        endian = '>' if message.is_bigendian else '<'
        if message.encoding == '32FC1':
            scale, dtype = 1.0, np.dtype(endian + 'f4')
        elif message.encoding == '16UC1':
            scale, dtype = 0.001, np.dtype(endian + 'u2')
        else:
            raise ValueError(f'Unexpected depth encoding {message.encoding}')
        values = np.ndarray((message.height, message.width), dtype=dtype, buffer=message.data,
                            strides=(message.step, dtype.itemsize))
        if scale != 1.0:
            values = values.astype(np.float32) * scale
        self.valid_depth_fractions[stamp] = float(np.mean(np.isfinite(values) & (values > 0)))
        if stamp in self.marker_pixels:
            self.sample_markers(stamp, values)
        else:
            self.pending_depth[stamp] = values
            if len(self.pending_depth) > 5:
                self.pending_depth.pop(next(iter(self.pending_depth)))

    def sample_markers(self, stamp, values):
        for identifier, u, v in self.marker_pixels[stamp]:
            z = float(values[v, u])
            if np.isfinite(z) and z > 0:
                self.marker_depths.setdefault(identifier, []).append(z)

    def info(self, message):
        self.note('camera_info', message)
        self.intrinsics = [message.k[0], message.k[4], message.k[2], message.k[5]]

    def pose(self, message):
        self.note('robot_pose', message)

    def check_tf(self):
        try:
            self.buffer.lookup_transform('map', OPTICAL, Time())
        except TransformException:
            return False
        return True

    def report(self, stamped_tf):
        stream_data = {}
        for stream, stamps in self.stamps.items():
            arrivals = self.arrivals[stream]
            wall_span = arrivals[-1] - arrivals[0]
            sim_span = (stamps[-1] - stamps[0]) / 1e9
            stream_data[stream] = {
                'frames': self.frames[stream],
                'wall_hz': round((len(stamps) - 1) / wall_span, 3) if wall_span > 0 else None,
                'header_hz': round((len(stamps) - 1) / sim_span, 3) if sim_span > 0 else None,
            }
        paired = set(self.stamps.get('rgb', [])) & set(self.stamps.get('depth', []))
        paired &= set(self.stamps.get('camera_info', []))
        fractions = list(self.valid_depth_fractions.values())
        return {
            'streams': stream_data,
            'other_topic_message_count': self.topic_messages,
            'static_tf_edges': sorted(self.edges),
            'dynamic_tf_edges': sorted(self.dynamic_edges),
            'map_to_optical_latest': self.check_tf(),
            'map_to_optical_at_image_stamp': stamped_tf,
            'rgb_depth_info_equal_stamp_count': len(paired),
            'paired_stamp_tf_fraction': round(stamped_tf / len(paired), 4) if paired else None,
            'intrinsics_fx_fy_cx_cy': self.intrinsics,
            'rgb_nonblack_frames': self.nonblack,
            'rgb_flat_frames': self.flat_rgb,
            'depth_valid_pixel_fraction_min_median_max': (
                [round(item, 4) for item in (min(fractions), statistics.median(fractions),
                                             max(fractions))] if fractions else None),
            'marker_frames': self.marker_counts,
            'marker_valid_depth_count_min_m_median_m_max_m': {
                identifier: [len(depths), *(round(item, 3) for item in
                                           (min(depths), statistics.median(depths), max(depths)))]
                for identifier, depths in self.marker_depths.items()
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=10.0)
    parser.add_argument('--require-markers', action='store_true')
    args = parser.parse_args()
    cv2.setNumThreads(1)
    rclpy.init(args=['--ros-args', '-p', 'use_sim_time:=true'])
    node = StreamCheck()
    # Keep checking new pairs after the later TF samples have had time to arrive.
    ready = set()
    deadline = time.monotonic() + args.seconds
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.08)
        rgb_stamps = node.stamps.get('rgb', [])
        if len(rgb_stamps) < 3:
            continue
        for stamp in rgb_stamps[-7:-2]:
            if stamp in ready or stamp not in node.valid_depth_fractions:
                continue
            if node.buffer.can_transform('map', OPTICAL, Time(nanoseconds=stamp)):
                ready.add(stamp)
    paired = ready.intersection(node.stamps.get('camera_info', []))
    report = node.report(len(paired))
    print(json.dumps(report, indent=2))
    node.destroy_node()
    rclpy.shutdown()
    expected = {'rgb': OPTICAL, 'depth': OPTICAL, 'camera_info': OPTICAL, 'robot_pose': 'map'}
    frames_ok = all(set(node.frames.get(stream, {})) == {frame} for stream, frame in expected.items())
    rgb_ok = node.nonblack > node.flat_rgb
    depth_ok = any(value > 0 for value in node.valid_depth_fractions.values())
    markers_ok = not args.require_markers or {1, 2, 10, 11} <= node.marker_depths.keys()
    dynamic_ok = {('map', 'odom'), ('odom', 'base_footprint')} <= node.dynamic_edges
    required = {'/clock', '/map', '/scan', '/odom', '/tf', '/tf_static'}
    return 0 if (frames_ok and rgb_ok and depth_ok and markers_ok and paired and dynamic_ok
                 and required <= node.topic_messages.keys() and STATIC_EDGES <= node.edges
                 and report['map_to_optical_latest']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
