"""Gazebo sensor adapter. Only the local simulation's kinematic models are driven."""
import base64
import json
import math
import queue
import sys
import threading
import time
import traceback
from xml.etree import ElementTree as ET

import cv2
import numpy as np
import rclpy
from gazebo_msgs.msg import ModelStates
from gazebo_msgs.srv import SetEntityState, SpawnEntity
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import Image, LaserScan, JointState
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from sensors import HeightMap

import park
from vision import Detector, PoseHistory, Tracker

UNITS = ("uav", "g1", "g2")
cv2.setNumThreads(1)


def send(packet_type, **fields):
    print("@" + json.dumps(dict(type=packet_type, **fields), separators=(",", ":"), ensure_ascii=False,
                           allow_nan=False), flush=True)


def read_orders(q):
    try:
        for line in sys.stdin:
            try:
                q.put(json.loads(line))
            except (ValueError, TypeError):
                pass
    finally:
        q.put(dict(action="shutdown"))


def quaternion(pose, x, y, z, yaw):
    pose.position.x, pose.position.y, pose.position.z = float(x), float(y), float(z)
    pose.orientation.z, pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)


def stamp(msg):
    s = msg.header.stamp
    return s.sec + s.nanosec / 1e9


class Ros(Node):
    def __init__(self):
        super().__init__("park_fleet")
        self.move = self.create_client(SetEntityState, "/gazebo/set_entity_state")
        self.create = self.create_client(SpawnEntity, "/spawn_entity")
        self.busy = {}
        self.last_cmd = {}
        self.messages = {}
        self.frames = {}
        self.evidence_frames = {}
        self.frame_poses = {}
        self.scans = {}
        self.poses = {}
        self.sent_at = {}
        self.observed = {}
        self.tags = {}
        self.spawned = []
        self.clock = 0.
        self.sim_clock = None
        self.last_states = 0.
        self.blocks = {}
        self.block_pending = {}
        self.arm_feedback = {}
        self.arm_pub = {}
        self.height = HeightMap()
        self.depth_msg = None
        self.create_subscription(Image, '/uav/height/depth/image_raw',self.depth,qos_profile_sensor_data)
        for dev in ('g1','g2'):
            self.arm_pub[dev] = self.create_publisher(JointTrajectory, f'/{dev}/set_joint_trajectory', 1)
            self.create_subscription(JointState, f'/{dev}/joint_states',
                lambda m, k=dev:self.joint(k,m),qos_profile_sensor_data)
        self.det = Detector()
        self.tracker = Tracker()
        self.history = PoseHistory()
        self.create_subscription(Clock, "/clock", self.on_clock, qos_profile_sensor_data)
        self.create_subscription(ModelStates, "/gazebo/model_states", self.states, qos_profile_sensor_data)
        for name in UNITS:
            self.create_subscription(Image, f"/{name}/camera/image_raw",
                lambda m, dev=name: self.image(dev, m), qos_profile_sensor_data)
            if name != "uav":
                self.create_subscription(LaserScan, f"/{name}/scan",
                    lambda m, dev=name: self.scan(dev, m), qos_profile_sensor_data)

    def depth(self, msg):
        self.depth_msg = msg

    def integrate_depth(self):
        m = self.depth_msg
        self.depth_msg = None
        if m is None or m.encoding.upper()!='32FC1':return
        ts=stamp(m)
        pose, gap=self.history.get('uav',ts)
        if pose is None:return
        buf=np.frombuffer(m.data,dtype='>f4' if m.is_bigendian else '<f4')
        self.height.add(ts,pose,buf.reshape(m.height,m.step//4)[:,:m.width])

    def joint(self, dev, m):
        if 'blade_slide' not in m.name:return
        pos=m.position[m.name.index('blade_slide')]
        if math.isfinite(pos):
            self.arm_feedback[dev]=(max(0.,min(1.,pos/park.SLIDE)),time.monotonic())

    def arm(self, dev, extend):
        # One feedback-bounded step, never enqueue a timed movement past an emergency stop.
        msg=JointTrajectory()
        msg.header.frame_id='world'
        msg.joint_names=['blade_slide']
        msg.points=[JointTrajectoryPoint(positions=[float(extend)*park.SLIDE])]
        self.arm_pub[dev].publish(msg)

    def freeze(self):
        self.block_pending.clear()
        for dev,(position,_) in self.arm_feedback.items():
            self.arm(dev,position)

    def on_clock(self, m):
        self.sim_clock = m.clock.sec + m.clock.nanosec / 1e9
        self.history.sync(self.sim_clock, time.monotonic())

    def image(self, name, m):
        self.history.sync(stamp(m), time.monotonic())
        self.messages[name] = m

    def states(self, m):
        now = time.monotonic()
        for name in UNITS:
            if name not in m.name:
                continue
            pose = m.pose[m.name.index(name)]
            t, q = pose.position, pose.orientation
            self.poses[name] = (t.x, t.y, t.z, math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z)))
            self.history.add(name, self.poses[name], now)
        for name,pose in zip(m.name,m.pose):
            if name.startswith('H') and name[1:].isdigit() and int(name[1:])>=12:
                self.blocks[name]=(pose.position.x,pose.position.y)
        self.last_states = now

    def scan(self, name, m):
        self.clock = max(self.clock, stamp(m))
        self.observed[name + "_scan"] = time.monotonic()
        self.history.sync(stamp(m), self.observed[name + "_scan"])
        self.scans[name] = (m.angle_min, m.angle_increment, m.range_max, np.asarray(m.ranges, dtype=np.float32))

    def cameras(self, enabled=None):
        for name, m in list(self.messages.items()):
            now = time.monotonic()
            if now - self.sent_at.get(name, 0) < .145:
                continue
            del self.messages[name]
            self.sent_at[name] = now
            n = 4 if m.encoding.lower() in ("rgba8","bgra8") else 3
            pixels = np.frombuffer(m.data, np.uint8).reshape(m.height, m.step)[:, :m.width*n].reshape(m.height, m.width,n)
            bgr = pixels[:,:,:3]
            if m.encoding.lower().startswith("rgb"):
                bgr = cv2.cvtColor(bgr, cv2.COLOR_RGB2BGR)
            else:
                bgr = bgr.copy()
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            ts = stamp(m)
            pose, gap = self.history.get(name, ts)
            self.frame_poses[name] = (ts, pose)
            tags = {}
            # Keep the video live during a stop but never let a simulated
            # offline sensor silently contribute to another robot's track.
            candidates = self.det.find(gray, name == "uav") if enabled is None or name in enabled else {}
            for i, pts in candidates.items():
                obs = tags[i] = self.tracker.observe(name, i, ts, pts, gray.shape, pose, gap)
                color = (96, 235, 64) if obs["xy"] is not None else (0, 185, 255)
                poly = np.rint(pts).astype(np.int32)
                cv2.polylines(bgr, [poly], True, color, 2, cv2.LINE_AA)
                x, y = poly.min(axis=0)
                label = (min(int(x), m.width-68), max(16, int(y)-5))
                for ink, width in (((20, 20, 20), 3), (color, 1)):
                    cv2.putText(bgr, f"ID {i}", label, cv2.FONT_HERSHEY_SIMPLEX,
                                .5, ink, width, cv2.LINE_AA)
            self.tags[name] = tags
            self.clock = max(self.clock, ts)
            self.observed[name] = now
            self.frames[name] = (ts, gray, tags)
            self.evidence_frames.pop(name, None)
            ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 76])
            if ok:
                jpeg = base64.b64encode(buf).decode("ascii")
                if tags:
                    self.evidence_frames[name] = (ts, jpeg)
                send("frame", device=name, jpeg=jpeg)

    def position(self, dev, pose):
        if dev in self.busy:
            if dev.startswith('H'):self.block_pending[dev]=pose
            return
        if not dev.startswith('H') and self.last_cmd.get(dev) == pose:
            return
        req = SetEntityState.Request()
        req.state.name = dev
        req.state.reference_frame = "world"
        quaternion(req.state.pose, *pose)
        self.last_cmd[dev] = pose
        future = self.busy[dev] = self.move.call_async(req)
        def done(f):
            self.busy.pop(dev, None)
            pending=self.block_pending.pop(dev,None)
            if f.exception() is not None or not f.result().success:
                self.last_cmd.pop(dev, None)
                send("error", text="Gazebo 无法更新 " + dev + " 位姿")
            if pending is not None:self.position(dev,pending)
        future.add_done_callback(done)

    def spawn(self, item):
        req = SpawnEntity.Request()
        req.name = item["id"]
        model = ET.fromstring(park.incident(item["kind"], item["id"], 0, 0, 0))
        req.xml = ET.tostring(model, encoding="unicode")
        quaternion(req.initial_pose, item["x"], item["y"], 0., item["yaw"])
        req.reference_frame = "world"
        future = self.create.call_async(req)
        future.add_done_callback(lambda f: self.spawned.append((item, f.result().success, f.result().status_message)))

    def online(self):
        return (len(self.arm_feedback)==2 and len(self.poses)==3 and len(self.observed)==5 and self.move.service_is_ready()
                and self.create.service_is_ready() and self.fresh())

    def fresh(self):
        return time.monotonic() - min([self.last_states, *self.observed.values()]) < 2.2


def main():
    rclpy.init(args=[])
    ros = Ros()
    q = queue.Queue()
    threading.Thread(target=read_orders, args=(q,), daemon=True).start()
    started = time.monotonic()
    step = status = last_diag = pose_at = 0.
    mission = None
    try:
        while rclpy.ok():
            rclpy.spin_once(ros, timeout_sec=.015)
            now = time.monotonic()
            while not q.empty():
                data = q.get()
                if data.get("action") == "shutdown":
                    return
                if mission:
                    mission.order(data)
            if mission is not None and now>=pose_at:
                send("poses",data=mission.poses())
                pose_at=pose_at+.1 if now-pose_at<.1 else now+.1
            if now - step < .025:
                continue
            enabled = set()
            if mission is not None and not mission.estop:
                enabled = {key for key, unit in mission.units.items() if unit.online}
            ros.cameras(enabled)
            if mission is None:
                if not ros.online():
                    if now - last_diag > 4:
                        print("Waiting", ros.poses, list(ros.observed), ros.move.service_is_ready(),
                              ros.create.service_is_ready(), ros.get_topic_names_and_types(), file=sys.stderr)
                        last_diag = now
                    if now - started > 95:
                        raise TimeoutError("Gazebo 整体传感器未就绪")
                    step = now
                    continue
                send("online", poses=ros.poses)
                if "--check" in sys.argv:
                    return
                from mission import Mission
                mission = Mission(ros, send)
            if now - step >= .06:
                if 'uav' in enabled:ros.integrate_depth()
                else:ros.depth_msg=None
                mission.update(now)
                step = now
                if now - status >= .25:
                    send("state", data=mission.snapshot())
                    status = now
    except (KeyboardInterrupt, ExternalShutdownException, BrokenPipeError):
        pass
    finally:
        ros.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
