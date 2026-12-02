#!/usr/bin/env python3
"""Drive the Gazebo-only capture route for 45 seconds of simulation time."""
import time

from geometry_msgs.msg import Twist
import rclpy
from rclpy.node import Node


# (end in simulation seconds, linear m/s, angular rad/s)
PHASES = ((2, 0.0, 0.0), (6, 0.13, 0.0), (20, 0.0, 0.45),
          (25, -0.12, 0.0), (41, 0.0, -0.40), (45, 0.0, 0.0))


def main():
    rclpy.init(args=['--ros-args', '-p', 'use_sim_time:=true'])
    node = Node('m1_capture_drive')
    publisher = None
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.10)
            clock_ok = node.get_clock().now().nanoseconds > 0
            endpoints = node.get_subscriptions_info_by_topic('/cmd_vel_safe')
            if clock_ok and endpoints:
                break
        if not clock_ok or {endpoint.node_name for endpoint in endpoints} != {'ruins_diff_drive'}:
            raise RuntimeError('Expected the M1 Gazebo bottom-layer subscriber and simulation clock')
        if node.get_publishers_info_by_topic('/cmd_vel_safe') or node.get_publishers_info_by_topic(
                '/cmd_vel_nav'):
            raise RuntimeError('Capture requires Nav2, M6 and the local relay to be off')
        publisher = node.create_publisher(Twist, '/cmd_vel_safe', 10)
        start = node.get_clock().now()
        elapsed = 0.0
        deadline = time.monotonic() + 100
        for end, linear, angular in PHASES:
            message = Twist()
            message.linear.x = linear
            message.angular.z = angular
            print(f'{elapsed:.2f}–{end:.2f} sim s  vx={linear:.2f} wz={angular:.2f}', flush=True)
            while elapsed < end:
                if time.monotonic() > deadline:
                    raise TimeoutError('Simulation clock did not finish the capture route')
                publisher.publish(message)
                rclpy.spin_once(node, timeout_sec=0.05)
                elapsed = (node.get_clock().now() - start).nanoseconds / 1e9
        print(f'Completed {elapsed:.2f} simulated seconds', flush=True)
    finally:
        if publisher is not None:
            for _ in range(4):
                publisher.publish(Twist())
                time.sleep(0.05)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
