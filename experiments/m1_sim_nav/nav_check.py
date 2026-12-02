#!/usr/bin/env python3
"""Send NavigateToPose goals and write a candidate only after live validation."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys
import time

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped, Twist
from nav2_msgs.action import DriveOnHeading, NavigateToPose, Spin
from nav_msgs.msg import OccupancyGrid, Odometry
import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data


HOME = {'name': '起始安全区', 'x': 0.0, 'y': 0.0, 'yaw': 0.0}
ZONES = {
    'zone_A': {'aliases': ['A区', '东侧A区', '东区'],
               'waypoints': [{'x': 3.85, 'y': 0.80, 'yaw': 0.0}]},
    'zone_B': {'aliases': ['B区', '通道B区', '北侧区域'],
               'waypoints': [{'x': 2.525, 'y': 3.30, 'yaw': 1.5708}]},
    'zone_C': {'aliases': ['C区', '西侧废墟', '南侧区域'],
               'waypoints': [{'x': -2.60, 'y': -2.00, 'yaw': -1.5708}]},
}
GOALS = {label: zone['waypoints'][0] for label, zone in ZONES.items()}
MAPPING_ROUTE = (
    (0.55, 0.0), (1.80, 1.10), (2.525, 1.28), (2.525, 2.50),
    (2.525, 1.28), (3.55, 1.15), (2.525, 1.28), (1.80, 1.10),
    (0.0, 0.0), (-1.25, -1.0), (-2.40, -1.75),
)
XY_TOLERANCE = 0.16
YAW_TOLERANCE = 0.20


def coordinates(pose):
    q = pose.orientation
    yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y**2 + q.z**2))
    return pose.position.x, pose.position.y, yaw


class NavigationCheck(Node):
    def __init__(self):
        super().__init__('m1_navigation_check')
        self.client = ActionClient(self, NavigateToPose, '/navigate_to_pose')
        self.spin_client = ActionClient(self, Spin, '/spin')
        self.drive_client = ActionClient(self, DriveOnHeading, '/drive_on_heading')
        self.map = None
        self.pose = None
        self.goal_label = ''
        self.trace = []
        self.commands = []
        self.odom = []
        self.create_subscription(OccupancyGrid, '/map', self.on_map,
                                 QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.create_subscription(PoseStamped, '/robot_pose', self.on_pose, 10)
        self.create_subscription(Twist, '/cmd_vel_nav', self.on_command, 50)
        self.create_subscription(Odometry, '/odom', self.on_odom, qos_profile_sensor_data)

    def on_map(self, message):
        self.map = message

    def on_pose(self, message):
        self.pose = message.pose
        stamp = message.header.stamp
        if self.goal_label:
            self.trace.append((self.goal_label, stamp.sec + stamp.nanosec / 1e9,
                               *coordinates(message.pose)))

    def on_command(self, message):
        command = (*[getattr(message.linear, axis) for axis in 'xyz'],
                   *[getattr(message.angular, axis) for axis in 'xyz'])
        self.commands.append((time.monotonic(), command))

    def on_odom(self, message):
        twist = message.twist.twist
        self.odom.append((time.monotonic(), twist.linear.x, twist.angular.z))

    def wait_for(self, condition, timeout, description):
        deadline = time.monotonic() + timeout
        while not condition():
            if time.monotonic() >= deadline:
                raise TimeoutError(description)
            rclpy.spin_once(self, timeout_sec=0.025)

    def settle(self, seconds):
        deadline = time.monotonic() + seconds
        self.wait_for(lambda: time.monotonic() >= deadline, seconds + 1, 'settle')

    def require_local_graph(self):
        def is_ready():
            endpoint = self.get_publishers_info_by_topic('/cmd_vel_safe')
            return (self.map is not None and self.pose is not None and self.odom
                    and all(client.server_is_ready()
                            for client in (self.client, self.spin_client, self.drive_client))
                    and [entry.node_name for entry in endpoint] == ['m1_local_relay'])

        self.wait_for(is_ready, 90, 'Waiting for SLAM, Nav2 and the standalone M1 relay')
        self.settle(1.0)

    def accept(self, client, goal, label):
        future = client.send_goal_async(goal)
        self.wait_for(future.done, 8, f'{label}: no goal response')
        handle = future.result()
        if not handle.accepted:
            raise RuntimeError(f'{label}: goal rejected')
        return handle

    def send(self, label, point):
        self.goal_label = label
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = 'map'
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        goal.pose.pose.position.x = point['x']
        goal.pose.pose.position.y = point['y']
        goal.pose.pose.orientation.z = math.sin(point['yaw'] / 2)
        goal.pose.pose.orientation.w = math.cos(point['yaw'] / 2)
        return self.accept(self.client, goal, label)

    def run_mapping_behavior(self, client, goal):
        result = self.accept(client, goal, self.goal_label).get_result_async()
        self.wait_for(result.done, 25, f'{self.goal_label}: mapping behavior timed out')
        if result.result().status != GoalStatus.STATUS_SUCCEEDED:
            raise RuntimeError(f'{self.goal_label}: mapping behavior failed with '
                               f'status {result.result().status} at {coordinates(self.pose)}')
        self.settle(0.40)

    def map_route(self):
        # Use the local costmap's collision checks while observing cells that
        # the global planner must still consider unknown.
        for index, (target_x, target_y) in enumerate(MAPPING_ROUTE, 1):
            self.goal_label = f'mapping_{index:02d}'
            x, y, yaw = coordinates(self.pose)
            bearing = math.atan2(target_y - y, target_x - x)
            turn = math.remainder(bearing - yaw, 2 * math.pi)
            if abs(turn) > 0.025:
                spin = Spin.Goal()
                spin.target_yaw = turn
                spin.time_allowance.sec = 16
                self.run_mapping_behavior(self.spin_client, spin)
            x, y, _ = coordinates(self.pose)
            drive = DriveOnHeading.Goal()
            drive.target.x = math.hypot(target_x - x, target_y - y)
            drive.speed = 0.28
            drive.time_allowance.sec = 16
            self.run_mapping_behavior(self.drive_client, drive)
            print(json.dumps({'mapping_viewpoint': index, 'target_xy': [target_x, target_y],
                              'observed_xy_yaw': coordinates(self.pose)}), flush=True)
        self.settle(1.25)

    def reach(self, label, point):
        self.check_grid_point(point)
        start = time.monotonic()
        result = self.send(label, point).get_result_async()
        self.wait_for(result.done, 75, f'{label}: navigation timed out')
        self.settle(0.55)
        status = result.result().status
        x, y, yaw = coordinates(self.pose)
        xy_error = math.hypot(x - point['x'], y - point['y'])
        yaw_error = abs(math.remainder(yaw - point['yaw'], 2 * math.pi))
        report = {
            'goal': label, 'requested_xy_yaw': [point[key] for key in ('x', 'y', 'yaw')],
            'observed_xy_yaw': [round(value, 4) for value in (x, y, yaw)],
            'xy_error_m': round(xy_error, 4), 'yaw_error_rad': round(yaw_error, 4),
            'action_status': status, 'wall_seconds_including_settle': round(time.monotonic() - start, 3),
        }
        print(json.dumps(report), flush=True)
        if status != GoalStatus.STATUS_SUCCEEDED or xy_error > XY_TOLERANCE or yaw_error > YAW_TOLERANCE:
            raise RuntimeError(f'{label}: action status or observed endpoint outside goal tolerances')

    def cancel_while_moving(self):
        sent_at = time.monotonic()
        handle = self.send('cancel_toward_A', GOALS['zone_A'])
        result = handle.get_result_async()
        self.wait_for(
            lambda: self.commands and self.commands[-1][0] > sent_at
            and abs(self.commands[-1][1][0]) >= 0.08 and abs(self.odom[-1][1]) >= 0.05,
            20, 'Cancel trial never observed forward motion')
        last_nonzero = self.commands[-1][1]
        cancelled_at = time.monotonic()
        response = handle.cancel_goal_async()
        self.wait_for(response.done, 5, 'No cancel response')
        response_time = time.monotonic()
        self.wait_for(result.done, 5, 'No action result after cancel')
        self.settle(1.0)
        samples = [(timestamp, command) for timestamp, command in self.commands
                   if timestamp >= cancelled_at]
        zero_index = next((i for i, (_, command) in enumerate(samples) if not any(command)), None)
        latency_ms = None if zero_index is None else 1000 * (samples[zero_index][0] - cancelled_at)
        post_zero_commands = [] if zero_index is None else samples[zero_index + 1:]
        resumed = sum(any(command) for _, command in post_zero_commands)
        report = {
            'goal': 'cancel_toward_A', 'action_status': result.result().status,
            'cancel_accepted': bool(response.result().goals_canceling),
            'pre_cancel_cmd_vel_nav': last_nonzero,
            'cancel_request_to_response_ms': round((response_time - cancelled_at) * 1000, 2),
            'cancel_request_to_first_zero_ms': round(latency_ms, 2) if latency_ms is not None else None,
            'nonzero_commands_after_first_zero': resumed,
            'observed_odom_vx_wz_at_end': self.odom[-1][1:],
        }
        print(json.dumps(report), flush=True)
        if (not report['cancel_accepted'] or result.result().status != GoalStatus.STATUS_CANCELED
                or latency_ms is None or resumed):
            raise RuntimeError('Cancel did not produce a terminal zero command')

    def check_grid_point(self, point):
        info = self.map.info
        x, y, yaw = coordinates(info.origin)
        if self.map.header.frame_id != 'map' or abs(yaw) > 1e-6:
            raise ValueError('Expected an axis-aligned occupancy grid in the map frame')
        col = math.floor((point['x'] - x) / info.resolution)
        row = math.floor((point['y'] - y) / info.resolution)
        if not (0 <= row < info.height and 0 <= col < info.width):
            raise ValueError(f'Waypoint outside live occupancy grid: {point}')
        if self.map.data[row * info.width + col] != 0:
            raise ValueError(f'Waypoint is occupied or unknown in live occupancy grid: {point}')
        return [col, row]

    def candidate(self):
        grid = self.map
        info = grid.info
        x, y, _ = coordinates(info.origin)
        cells = {name: self.check_grid_point(point)
                 for name, point in {'home': HOME, **GOALS}.items()}
        bounds = dict(min_x=round(x, 6), max_x=round(x + info.width * info.resolution, 6),
                      min_y=round(y, 6), max_y=round(y + info.height * info.resolution, 6))
        print(json.dumps({'map': {'bounds_xy': bounds, 'width': info.width, 'height': info.height,
                                 'resolution': info.resolution, 'free_goal_cells_col_row': cells}}))
        return {'schema_version': '1.0', 'map_frame': 'map', 'bounds_xy': bounds,
                'home': HOME, 'zones': ZONES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--trace', type=Path, required=True)
    args = parser.parse_args()
    if args.candidate.exists() or args.trace.exists():
        parser.error('use new output paths to preserve earlier evidence')
    repo = Path(__file__).resolve().parents[2]
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(repo / 'interfaces'))
    from validate_contract import validate_zones

    rclpy.init(args=['--ros-args', '-p', 'use_sim_time:=true'])
    node = NavigationCheck()
    try:
        node.require_local_graph()
        node.map_route()
        node.reach('home_start', HOME)
        for label, point in GOALS.items():
            node.reach(label, point)
        node.reach('home_return', HOME)
        node.cancel_while_moving()
        payload = node.candidate()
        validate_zones(payload)
        with args.candidate.open('x', encoding='utf-8') as output:
            json.dump(payload, output, ensure_ascii=False, indent=2)
            output.write('\n')
        print('OK interfaces/validate_contract.py::validate_zones')
    finally:
        with args.trace.open('x', encoding='utf-8', newline='') as output:
            writer = csv.writer(output)
            writer.writerow(('goal', 'simulation_stamp_s', 'map_x_m', 'map_y_m', 'map_yaw_rad'))
            writer.writerows(node.trace)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
