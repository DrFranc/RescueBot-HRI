"""ROS 2 subscriber, TF2 synchronization and contract publisher for M2."""

from collections import deque
import json
import math
import time

import cv2
from message_filters import Subscriber, TimeSynchronizer
import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image
from std_msgs.msg import String
from tf2_ros import Buffer, TransformException, TransformListener

from .events import EventTracker, located, observations
from .perception import (
    CAMERA_TOPICS, DETECTIONS_TOPIC, MAP_FRAME, OPTICAL_FRAME, EvidenceStore, MarkerDetector,
    aligned_depth, asset_root, color_image, stamp_ns,
)


class VisionMap(Node):
    def __init__(self):
        super().__init__('m2_vision_map')
        self.declare_parameters('', [
            ('assets_dir', ''), ('detector_width', 640), ('max_hz', 8.0), ('min_score', 0.60),
            ('tf_wait_sec', 0.35), ('dedup_radius_m', 0.35), ('min_hits', 2),
        ])
        width = self.get_parameter('detector_width').value
        hz = self.get_parameter('max_hz').value
        self.min_score = self.get_parameter('min_score').value
        self.tf_wait = self.get_parameter('tf_wait_sec').value
        if (width not in {320, 640} or not 5 <= hz <= 10 or not 0 <= self.min_score <= 1
                or not math.isfinite(self.tf_wait) or not 0 <= self.tf_wait <= 1):
            raise ValueError('invalid vision parameters: width, max rate, min score or TF wait')
        self.interval_ns = round(1_000_000_000 / hz)
        self.detector = MarkerDetector(width)
        self.evidence = EvidenceStore(asset_root(self.get_parameter('assets_dir').value))
        self.tracker = EventTracker(self.get_parameter('dedup_radius_m').value,
                                    self.get_parameter('min_hits').value)
        self.pending = deque()
        self.last_stamp = None
        cv2.setNumThreads(1)

        self.tf_buffer = Buffer(node=self)
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.publisher = self.create_publisher(String, DETECTIONS_TOPIC, 10)
        sensor_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.subs = [Subscriber(self, kind, topic, qos_profile=sensor_qos)
                     for kind, topic in zip((Image, Image, CameraInfo), CAMERA_TOPICS)]
        self.sync = TimeSynchronizer(self.subs, 6)
        self.sync.registerCallback(self.process_frame)
        self.tf_timer = self.create_timer(0.02, self.publish_ready, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def process_frame(self, rgb, depth, info):
        stamp = stamp_ns(rgb.header)
        if self.last_stamp is not None:
            if stamp < self.last_stamp - 1_000_000_000:
                self.pending.clear()
                self.tracker.tracks.clear()
            elif stamp - self.last_stamp < self.interval_ns:
                return
        self.last_stamp = stamp
        try:
            image = color_image(rgb)
            candidates = list(observations(self.detector.detect(image), aligned_depth(rgb, depth, info),
                                           info, self.min_score))
        except (ValueError, cv2.error) as error:
            self.get_logger().warning(f'Skipping malformed camera triplet: {error}', throttle_duration_sec=2.0)
            return
        if candidates:
            self.pending.append((stamp, time.monotonic() + self.tf_wait, image, candidates))
        self.publish_ready()

    def publish_ready(self):
        while self.pending:
            stamp, deadline, image, candidates = self.pending[0]
            transform = None
            if any(reason is None for _, _, reason in candidates):
                try:
                    if stamp > 0:  # TF2 interprets zero as the latest transform.
                        transform = self.tf_buffer.lookup_transform(
                            MAP_FRAME, OPTICAL_FRAME, Time(nanoseconds=stamp, clock_type=ClockType.ROS_TIME),
                        ).transform
                except TransformException:
                    if time.monotonic() < deadline:
                        return
            self.pending.popleft()
            for marker, point, reason in candidates:
                mapped, reason = located(point, reason, transform)
                try:
                    event = self.tracker.accept(marker, stamp, mapped, reason, image, self.evidence)
                except (OSError, cv2.error) as error:
                    self.get_logger().error(f'Could not save detection evidence: {error}', throttle_duration_sec=2.0)
                    continue
                if event is not None:
                    self.publisher.publish(String(data=json.dumps(event, separators=(',', ':'), allow_nan=False)))


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = VisionMap()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
