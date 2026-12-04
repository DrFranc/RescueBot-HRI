"""Evaluate the real Humble SQLite bag without requiring a ROS graph."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import statistics
import sys
import time
from types import SimpleNamespace

import cv2
import numpy as np
from rosbags.highlevel import AnyReader
from rosbags.typesys import Stores, get_typestore
from scipy.spatial.transform import Rotation, Slerp


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'ros2_ws/src/m2_vision_map'))
sys.path.insert(0, str(REPO / 'interfaces'))

from m2_vision_map.events import EventTracker, located, observations
from m2_vision_map.perception import (
    CAMERA_TOPICS, DETECTIONS_TOPIC, MAP_FRAME, OPTICAL_FRAME, TARGETS, EvidenceStore,
    MarkerDetector, aligned_depth, asset_root, color_image, stamp_ns,
)
from validate_contract import validate


# M1 README positions in Gazebo world, not input to the M2 detector or tracker.
WORLD = {1: (2.60, 0.45, 0.34), 2: (-0.90, 2.40, 0.34),
         10: (-2.60, -0.25, 0.34), 11: (0.60, -2.45, 0.34)}


class RecordedTransforms:
    """Look up map <- camera using the recorded static edges and bracketed TF stamps."""

    def __init__(self, reader):
        dynamic = defaultdict(dict)
        self.edges = {}
        channels = [c for c in reader.connections if c.topic in {'/tf', '/tf_static'}]
        for connection, _, data in reader.messages(connections=channels):
            for message in reader.deserialize(data, connection.msgtype).transforms:
                parent, child = message.header.frame_id, message.child_frame_id
                transform = message.transform
                position = [transform.translation.x, transform.translation.y, transform.translation.z]
                rotation = [transform.rotation.x, transform.rotation.y, transform.rotation.z, transform.rotation.w]
                if connection.topic == '/tf_static':
                    self.edges[child] = parent, np.array(position), Rotation.from_quat(rotation), None
                else:
                    dynamic[(parent, child)][stamp_ns(message.header)] = position, rotation
        for (parent, child), samples in dynamic.items():
            if child in self.edges:
                raise ValueError(f'multiple recorded parents or static/dynamic conflict for {child}')
            times = np.array(sorted(samples)) / 1e9
            positions, quaternions = zip(*(samples[t] for t in sorted(samples)))
            self.edges[child] = parent, np.array(positions), Slerp(times, Rotation.from_quat(quaternions)), times

    def camera_to_map(self, stamp):
        when = stamp / 1e9
        frame = OPTICAL_FRAME
        rotation = Rotation.identity()
        position = np.zeros(3)
        seen = set()
        while frame != MAP_FRAME:
            if frame not in self.edges or frame in seen:
                return None
            seen.add(frame)
            frame, offset, orientation, times = self.edges[frame]
            if times is not None:
                if not times[0] <= when <= times[-1]:
                    return None
                offset = np.array([np.interp(when, times, axis) for axis in offset.T])
                orientation = orientation(when)
            position = orientation.apply(position) + offset
            rotation = orientation * rotation
        x, y, z, w = rotation.as_quat()
        return SimpleNamespace(translation=SimpleNamespace(x=position[0], y=position[1], z=position[2]),
                               rotation=SimpleNamespace(x=x, y=y, z=z, w=w))


def camera_triplets(reader):
    channels = [c for c in reader.connections if c.topic in CAMERA_TOPICS]
    # Image data are left on disk until needed. Only pending stamps have buffers.
    matched = defaultdict(dict)
    for connection, _, data in reader.messages(connections=channels):
        message = reader.deserialize(data, connection.msgtype)
        stamp = stamp_ns(message.header)
        packet = matched[stamp]
        packet[connection.topic] = message
        if len(packet) == len(CAMERA_TOPICS):
            yield stamp, tuple(packet[topic] for topic in CAMERA_TOPICS)
            del matched[stamp]
        for expired in [t for t in matched if t < stamp - 1_000_000_000]:
            del matched[expired]


def precision_recall(rows, labels):
    true_positive = false_positive = false_negative = 0
    observed = set()
    for row in rows:
        stamp = row['stamp_ns']
        if stamp not in labels:
            continue
        observed.add(stamp)
        actual, predicted = labels[stamp], set(row['marker_ids'])
        true_positive += len(actual & predicted)
        false_positive += len(predicted - actual)
        false_negative += len(actual - predicted)
    if observed != labels.keys():
        raise ValueError(f'{len(labels.keys() - observed)} labeled stamps are absent from the evaluated frames')
    predicted_count = true_positive + false_positive
    actual_count = true_positive + false_negative
    return {
        'labeled_frames': len(observed), 'tp': true_positive, 'fp': false_positive, 'fn': false_negative,
        'precision': true_positive / predicted_count if predicted_count else None,
        'recall': true_positive / actual_count if actual_count else None,
    }


@dataclass
class Trial:
    detector: MarkerDetector
    tracker: EventTracker
    frames: list
    events: list
    timings_ms: list

    @classmethod
    def create(cls, width):
        return cls(MarkerDetector(width), EventTracker(), [], [], [])

    def process(self, stamp, image, depth, info, transform, evidence):
        start = time.perf_counter_ns()
        markers = self.detector.detect(image)
        result = [(marker, *located(point, reason, transform))
                  for marker, point, reason in observations(markers, depth, info, 0.60)]
        self.timings_ms.append((time.perf_counter_ns() - start) / 1e6)
        localizations = []
        single_frame_confirmed = []
        for marker, mapped, reason in result:
            if mapped is not None:
                marker_id = marker.marker_id
                single_frame_confirmed.append(marker_id)
                localizations.append({
                    'id': marker_id, 'map_xyz_m': mapped.tolist(),
                    'map_to_world_xy_delta_m': float(np.linalg.norm(mapped[:2] - np.array(WORLD[marker_id][:2]))),
                    'map_to_world_xyz_delta_m': float(np.linalg.norm(mapped - WORLD[marker_id])),
                })
            event = self.tracker.accept(marker, stamp, mapped, reason, image, evidence)
            if event is not None:
                wire_event = json.loads(json.dumps(event, allow_nan=False))
                validate(DETECTIONS_TOPIC, wire_event)
                self.events.append(wire_event)
        self.frames.append({'stamp_ns': stamp, 'marker_ids': sorted({m.marker_id for m in markers}),
                            'single_frame_confirmed': single_frame_confirmed, 'localizations': localizations})

    def summary(self, labels):
        single = Counter(TARGETS[i][0] for row in self.frames for i in row['single_frame_confirmed'])
        emitted = Counter(event['target_id'] for event in self.events if event['status'] == 'confirmed')
        reasons = Counter(event['review_reason'] for event in self.events if event['review_reason'])
        positions = defaultdict(list)
        for row in self.frames:
            for point in row['localizations']:
                positions[TARGETS[point['id']][0]].append(point)
        stats = {}
        for target, samples in sorted(positions.items()):
            stats[target] = {
                'n': len(samples),
                'map_to_world_xy_mean_m': statistics.mean(s['map_to_world_xy_delta_m'] for s in samples),
                'map_to_world_xyz_mean_m': statistics.mean(s['map_to_world_xyz_delta_m'] for s in samples),
            }
        single_total, emitted_total = sum(single.values()), sum(emitted.values())
        delta = [sample['map_to_world_xy_delta_m'] for samples in positions.values() for sample in samples]
        return {
            'processed_frames': len(self.frames), 'core_fps': len(self.frames) * 1000 / sum(self.timings_ms),
            'core_p95_ms': float(np.percentile(self.timings_ms, 95)), 'single_frame_confirmed': dict(single),
            'dedup_confirmed': dict(emitted), 'needs_review_by_reason': dict(reasons), 'localization': stats,
            'map_to_world_xy_mean_m': statistics.mean(delta) if delta else None,
            'unique_confirmed_over_4': len(emitted),
            'single_frame_duplicate_fraction': (single_total - len(single)) / single_total if single_total else None,
            'dedup_duplicate_fraction': (emitted_total - len(emitted)) / emitted_total if emitted_total else None,
            'labeled_detection': precision_recall(self.frames, labels) if labels else None,
        }


def write_jsonl(path, values):
    path.write_text(''.join(json.dumps(value, allow_nan=False) + '\n' for value in values),
                    encoding='utf-8', newline='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bag', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--assets-dir', default='')
    parser.add_argument('--labels', type=Path, help='CSV with stamp_ns and space-separated visible_ids')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)
    evidence = EvidenceStore(asset_root(args.assets_dir), 'evidence/m2_offline')
    labels = {}
    if args.labels:
        with args.labels.open(newline='', encoding='utf-8') as label_file:
            labels = {int(row['stamp_ns']): {int(i) for i in row['visible_ids'].split()}
                      for row in csv.DictReader(label_file)}
    trials = {width: Trial.create(width) for width in (640, 320)}
    last_stamp = -1_000_000_000
    triplets = tf_frames = 0
    store = get_typestore(Stores.ROS2_HUMBLE)
    with AnyReader([args.bag], default_typestore=store) as reader:
        counts = {connection.topic: connection.msgcount for connection in reader.connections}
        tf = RecordedTransforms(reader)
        for stamp, (rgb, depth, info) in camera_triplets(reader):
            triplets += 1
            if stamp - last_stamp < 125_000_000:
                continue
            last_stamp = stamp
            transform = tf.camera_to_map(stamp)
            tf_frames += transform is not None
            image = color_image(rgb)
            depth_data = aligned_depth(rgb, depth, info)
            for trial in trials.values():
                trial.process(stamp, image, depth_data, info, transform, evidence)
    summary = {'message_counts': counts, 'exact_triplets': triplets, 'processed_triplets_with_tf': tf_frames,
               'trials': {width: trial.summary(labels) for width, trial in trials.items()}}
    for width, trial in trials.items():
        write_jsonl(args.output / f'frames_{width}.jsonl', trial.frames)
        write_jsonl(args.output / f'events_{width}.jsonl', trial.events)
    result = json.dumps(summary, indent=2, allow_nan=False) + '\n'
    (args.output / 'bag_metrics.json').write_text(result, encoding='utf-8', newline='\n')
    print(result, end='')


if __name__ == '__main__':
    main()
