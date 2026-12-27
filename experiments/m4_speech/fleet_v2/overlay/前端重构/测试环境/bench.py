"""隔离的前端测试台。

真实部分  desk.Desk / control.Control / mission.Mission / survey / vision / metrics / report 原代码
替代部分  ROS 与 Gazebo 传输、机载相机(scene.py)、激光射线、麦克风与识别结果、手势摄像头
页面里的画面和坐标全部来自本测试台，只用于检查界面，不能当作仿真实测数据。
每轮记录写进系统临时目录，不会进入项目的「启动日志」。

用法  python -X utf8 bench.py [--web 目录] [--port-file 文件] [--speed 1.6]
控制  http://127.0.0.1:<控制端口>/  POST JSON，见 Bench.op
"""
import argparse, base64, json, queue, sys, tempfile, threading, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import cos, sin, pi
from pathlib import Path

import numpy as np
from importlib.util import find_spec
if find_spec('cv2') is None:
    sys.path.append(str(Path(__file__).resolve().parents[2]/'runtime/gesture/Lib/site-packages'))
import cv2
from scene import FLEET, Scene, park
import control, desk, mission
from survey import Survey
from sensors import HeightMap
from vision import Detector, Tracker

REPLIES = {"normal": "听得到，我在这里，我没有受伤，请帮我出去。", "injured": "我的腿受伤了，动不了，请尽快来帮助我。",
           "group": "我在这里，身边还有两个人，我们需要帮助。"}


class World:
    """与 ros_link.Ros 同形的运动学世界。"""
    def __init__(self, speed):
        self.speed, self.scene = speed, Scene()
        self.poses = {k: (*p, .5 if k == 'uav' else 0., pi/2) for k, p in mission.HOME.items()}
        self.clock = self.sim_clock = 10.
        self.wall = time.monotonic()
        self.height = HeightMap()  # No real depth sensor here. All cells remain unobserved.
        self.blocks = {}
        self.arm_feedback = {k:(0., self.wall) for k in ('g1','g2')}
        self.scans, self.frames, self.frame_poses, self.evidence_frames, self.spawned = {}, {}, {}, {}, []
        self.healthy, self.jpeg, self.pending_frames = True, {}, {}
        self.det, self.tracker, self.lock = Detector(), Tracker(), threading.Lock()
        self.n = 20
        self.solid = np.zeros((40*self.n, 50*self.n), np.uint8)
        for o in park.obstacles():
            self.wallbox(*o[:5])
        self.walls, self.items = self.solid.copy(), {}

    def wallbox(self, x, y, w, d, yaw):
        poly = cv2.boxPoints((((x+25)*self.n, (20-y)*self.n), (w*self.n, d*self.n), -yaw*180/pi))
        cv2.fillConvexPoly(self.solid, np.int32(np.rint(poly)), 1)

    def include(self, item):
        tag = int(item['id'][1:])+(9 if item['id'] in ('H01', 'H02') else 0)
        with self.lock:
            self.scene.place(item, tag)
        self.items[item['id']] = item = dict(item, prop=len(self.scene.props)-1)
        self.stamp(item)
        if item['kind']=='block':self.blocks[item['id']]=(item['x'],item['y'])

    def arm(self, dev, extend):
        self.arm_feedback[dev]=(extend,time.monotonic())

    def freeze(self):
        # Synchronous world has no queued arm or position requests.
        pass

    def stamp(self, item):
        for o in park.incident_obstacles(item['kind'], item['x'], item['y'], item['yaw']):
            self.wallbox(*o[:5])

    def fresh(self): return self.healthy
    def position(self, dev, pose):
        if dev in self.items:          # 被推动的障碍，激光与画面同步更新
            self.blocks[dev]=pose[:2]
            it = self.items[dev]
            it.update(x=pose[0], y=pose[1], yaw=pose[3])
            self.solid[:] = self.walls
            for v in self.items.values():
                self.stamp(v)
            with self.lock:
                self.scene.shift(it['prop'], 'block', it)
            return
        self.poses[dev] = pose

    def spawn(self, item):
        self.include(item)
        self.spawned.append((item, True, ''))

    def tick(self):
        now = time.monotonic()
        self.arm_feedback={k:(x,now) for k,(x,_) in self.arm_feedback.items()}
        self.clock += min(.12, now-self.wall)*self.speed
        self.sim_clock, self.wall = self.clock, now

    def lidar(self):
        r = np.arange(.12, 16, .05)
        a = -pi+2*pi/359*np.arange(360)
        for k in ('g1', 'g2'):
            x, y, _, yaw = self.poses[k]
            i = np.int32((x+25+np.outer(np.cos(a+yaw), r))*self.n)
            j = np.int32((20-y-np.outer(np.sin(a+yaw), r))*self.n)
            out = (i < 0) | (j < 0) | (i >= 50*self.n) | (j >= 40*self.n)
            hit = out | (self.solid[np.clip(j, 0, 40*self.n-1), np.clip(i, 0, 50*self.n-1)] > 0)
            first = np.where(hit.any(1), r[hit.argmax(1)], 16.)
            self.scans[k] = (-pi, 2*pi/359, 16., np.float32(first))

    def film(self, enabled):
        for k in ('uav', 'g1', 'g2'):
            ts, poses = self.clock, dict(self.poses)
            with self.lock:
                bgr = self.scene.view(k, poses)
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            tags = {}
            for i, pts in (self.det.find(gray, k == 'uav') if k in enabled else {}).items():
                obs = tags[i] = self.tracker.observe(k, i, ts, pts, gray.shape, poses[k], .01)
                color = (96, 235, 64) if obs['xy'] is not None else (0, 185, 255)
                poly = np.rint(pts).astype(np.int32)
                cv2.polylines(bgr, [poly], True, color, 2, cv2.LINE_AA)
                p = (min(int(poly[:, 0].min()), bgr.shape[1]-68), max(16, int(poly[:, 1].min())-5))
                cv2.putText(bgr, f'ID {i}', p, cv2.FONT_HERSHEY_SIMPLEX, .5, (20, 20, 20), 3, cv2.LINE_AA)
                cv2.putText(bgr, f'ID {i}', p, cv2.FONT_HERSHEY_SIMPLEX, .5, color, 1, cv2.LINE_AA)
            jpg = cv2.imencode('.jpg', bgr, [cv2.IMWRITE_JPEG_QUALITY, 76])[1].tobytes()
            self.pending_frames[k] = (ts, gray, tags, poses[k], jpg)


HAND = [(0, 0), (-.32, -.22), (-.55, -.48), (-.72, -.7), (-.88, -.88), (-.26, -.82), (-.32, -1.18), (-.35, -1.4), (-.37, -1.6),
        (-.02, -.88), (-.03, -1.28), (-.03, -1.52), (-.03, -1.74), (.2, -.82), (.25, -1.18), (.27, -1.4), (.29, -1.6),
        (.4, -.7), (.5, -.95), (.56, -1.12), (.62, -1.28)]


def hand_frame(t, up):
    """示意画面，写明测试字样，避免与真人摄像头混淆。"""
    img = np.zeros((360, 480, 3), np.uint8)
    img[:] = np.uint8(np.linspace(52, 30, 360))[:, None, None]*np.array([1.1, 1.02, .95])
    cx, cy, k = 240+10*sin(t), 292, 132
    if up:
        pts = [(int(cx+x*k), int(cy+y*k)) for x, y in HAND]
        for a in (0, 5, 9, 13, 17):
            cv2.line(img, pts[0], pts[a if a else 1], (150, 160, 168), 2, cv2.LINE_AA)
        for s in (1, 5, 9, 13, 17):
            for i in range(s, s+3):
                cv2.line(img, pts[i], pts[i+1], (150, 160, 168), 2, cv2.LINE_AA)
        for p in pts:
            cv2.circle(img, p, 5, (240, 200, 170), -1, cv2.LINE_AA)
    cv2.putText(img, 'TEST BENCH / SYNTHETIC HAND', (112, 338), cv2.FONT_HERSHEY_SIMPLEX, .48, (140, 150, 156), 1, cv2.LINE_AA)
    return cv2.imencode('.jpg', img)[1].tobytes()


class BenchControl(control.Control):
    def __init__(self, run, speed):
        super().__init__(run)
        self.world, self.orders, self.speech = World(speed), queue.Queue(), queue.Queue()
        self.next_heard, self.phase, self.muted = '一号车去办公楼', 'offline', False
        self.freeze = False

    def write(self, name, d):
        if name == 'sim':
            self.orders.put(d)
        elif name == 'speech' and not self.muted:
            self.speech.put(d)
        else:
            return False
        return True

    def begin(self, delay=0):
        self.log('system', '正在装载工业园、两台地面车和无人机')
        for fn in (self.simulate, self.talk):
            control.thread(fn, *([delay] if fn == self.simulate else []))

    def simulate(self, delay):
        time.sleep(delay)
        w = self.world
        for it in park.sites():
            it['kind'] = 'victim' if it['id'][0] == 'V' else 'hazard'
            w.include(it)
        self.on(dict(type='online'))
        self.m = m = mission.Mission(w, lambda typ, **d: self.on(dict(type=typ, **d)))
        control.thread(self.shoot)
        scan = status = poses = 0
        while not self.done.is_set():
            time.sleep(.03)
            try:
                while not self.orders.empty():
                    m.order(self.orders.get())
                m.beat = time.monotonic()
                w.tick()
                now = time.monotonic()
                if now-scan > .12:
                    w.lidar(); scan = now
                for k in list(w.pending_frames):
                    ts, gray, tags, pose, jpg = w.pending_frames.pop(k)
                    w.frames[k], w.frame_poses[k] = (ts, gray, tags), (ts, pose)
                    if tags: w.evidence_frames[k] = (ts, base64.b64encode(jpg).decode())
                    else: w.evidence_frames.pop(k, None)
                    self.frames[k], self.frame_at[k] = jpg, now
                m.update(now)
                if now>=poses and not self.freeze:
                    self.on(dict(type='poses',data=m.poses()))
                    poses=poses+.1 if now-poses<.1 else now+.1
                if now-status > .25 and not self.freeze:
                    self.on(json.loads(json.dumps(dict(type='state', data=m.snapshot())))); status = now
            except Exception:
                traceback.print_exc()

    def shoot(self):
        while not self.done.is_set():
            t = time.monotonic()
            try:
                self.world.film({k for k, u in self.m.units.items() if u.online} if not self.m.estop else set())
            except Exception:
                traceback.print_exc()
            time.sleep(max(.01, .2-(time.monotonic()-t)))

    def say(self, phase, text=''):
        self.phase = phase
        self.on(dict(type='voice', phase=phase, text=text))

    def talk(self):
        self.say('offline', '加载语音模型'); time.sleep(1.5); self.say('ready')
        while not self.done.is_set():
            d = self.speech.get()
            a = d.get('action')
            if a == 'cancel': self.say('ready')
            elif a == 'start':
                self.say('starting'); time.sleep(.5); self.say('recording')
            elif a == 'stop':
                self.say('processing'); time.sleep(1.1)
                if self.next_heard: self.on(dict(type='heard', text=self.next_heard)); time.sleep(.1); self.say('ready')
                else: self.say('error', '未听到有效指令，请在安静环境靠近麦克风重试。')
            elif a == 'inquiry':
                self.say('busy', '正在询问 '+d['target'])
                text = d.get('reply') or REPLIES.get(d.get('profile'), '')
                time.sleep(4.2 if text else 6)
                self.on(dict(type='answer', session=d['session'], target=d['target'], status='ok' if text else 'timeout', text=text))
                self.say('ready')

    def camera(self, on, gesture='未检测到手势', event=''):
        self.gesture_now, self.gesture_event = gesture, event
        self.cam = on
        if on and not getattr(self, 'cam_thread', None):
            self.cam_thread = control.thread(self._camera)

    def _camera(self):
        while not self.done.is_set():
            if self.cam:
                t = time.monotonic()
                self.on(dict(type='hand', jpeg=base64.b64encode(hand_frame(t, '未' not in self.gesture_now)).decode(),
                             gesture=self.gesture_now, event=self.gesture_event, captured=time.perf_counter()))
                self.gesture_event = ''
            time.sleep(.15)


class Bench:
    def __init__(self, a):
        self.run = Path(tempfile.mkdtemp(prefix='rescuebot-bench-'))
        if a.web:
            desk.HERE = Path(a.web).resolve()
            assert desk.HERE.name == 'web' or (desk.HERE/'index.html').is_file()
            root = desk.HERE
            desk.HERE = type('Root', (), {'__truediv__': lambda s, k: root if k == 'web' else FLEET/k})()
        self.c = BenchControl(self.run, a.speed)
        self.srv = desk.Desk(self.c)
        self.outage = False
        orig = desk.Handler.do_GET
        bench = self

        def get(h):
            if bench.outage and h.path.startswith(('/api', '/cam')):
                h.close_connection = True
                return
            return orig(h)
        self.srv.RequestHandlerClass = type('H', (desk.Handler,), {'do_GET': get})
        control.thread(self.srv.serve_forever)

    def ticket(self):
        import secrets
        self.srv.ticket = '/enter/'+secrets.token_urlsafe(24)
        return 'http://'+self.srv.host+self.srv.ticket

    def op(self, d):
        c, k = self.c, d.get('op')
        if k == 'ticket': return self.ticket()
        if k == 'begin': c.begin(d.get('delay', 0))
        elif k == 'post': return c.post(d['cmd'])
        elif k == 'state': return c.snapshot()
        elif k == 'battery': c.m.units[d['device']].battery = d['value']
        elif k == 'elapsed': c.m.begin -= d['add']
        elif k == 'camera': c.camera(d.get('on', True), d.get('gesture', '未检测到手势'), d.get('event', ''))
        elif k == 'heard': c.next_heard = d['text']
        elif k == 'phase': c.say(d['phase'], d.get('text', ''))
        elif k == 'outage': self.outage = bool(d['on'])
        elif k == 'freeze': c.freeze = bool(d['on'])
        elif k == 'teleport': c.world.poses[d['device']] = tuple(d['pose'])
        elif k == 'speed': c.world.speed = d['value']
        elif k == 'quit': c.done.set()
        else: return '未知操作'
        return 'ok'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--web'); p.add_argument('--port-file', default='bench-port.txt'); p.add_argument('--speed', type=float, default=1.6)
    a = p.parse_args()
    b = Bench(a)

    class Remote(BaseHTTPRequestHandler):
        def log_message(self, *x): pass
        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            try: out = json.dumps(b.op(d), ensure_ascii=False).encode()
            except Exception as e: out = json.dumps('ERR '+repr(e)).encode()
            self.send_response(200); self.send_header('Content-Length', str(len(out))); self.end_headers(); self.wfile.write(out)
    remote = ThreadingHTTPServer(('127.0.0.1', 0), Remote)
    control.thread(remote.serve_forever)
    Path(a.port_file).write_text(str(remote.server_port))
    print('测试台', b.srv.host, '控制端口', remote.server_port, '记录', b.run, flush=True)
    while not b.c.done.wait(.5): pass
    b.c.job.Close()


if __name__ == '__main__':
    main()
