"""Capture and validate the actual /hazard/detections ROS topic as JSONL."""

import argparse
import json
from pathlib import Path
import sys
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'interfaces'))
from validate_contract import parse_json, validate

TOPIC = '/hazard/detections'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--seconds', type=float, default=65.0)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error('--seconds must be positive')
    rclpy.init(args=[])
    node = Node('m2_capture_detections')
    count = 0
    try:
        with args.output.open('x', encoding='utf-8') as stream:
            def capture(message):
                nonlocal count
                event = parse_json(message.data)
                validate(TOPIC, event)
                stream.write(json.dumps(event, ensure_ascii=False) + '\n')
                stream.flush()
                count += 1

            subscription = node.create_subscription(String, TOPIC, capture, 20)
            print(f'Listening on {subscription.topic_name}', flush=True)
            end = time.monotonic() + args.seconds
            while rclpy.ok() and (remaining := end - time.monotonic()) > 0:
                rclpy.spin_once(node, timeout_sec=min(remaining, 0.2))
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    print(f'Validated {count} messages from {TOPIC}')
    return 0 if count else 1


if __name__ == '__main__':
    sys.exit(main())
