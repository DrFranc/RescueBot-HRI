"""统一命令、低空巡逻与清障的离线回归。只替换 ROS 传输和时钟。"""
from math import dist, tan
import re
import unittest

import numpy as np

from test_mission import MissionTests as _Base, mission
import orders
import park


class OrderTests(_Base):
    # 只复用夹具，不重复执行父类用例
    def add_block(self, x=0., y=2.):
        self.order('inject', kind='block', x=x, y=y)
        self.ros.complete_spawn()
        self.tick()
        return next(t for t in self.m.targets.values() if t['kind'] == 'block')

    def see(self, tag, n=2):
        for _ in range(n):
            self.frame('uav', tag)

    def run_for(self, seconds, until=lambda: False, dt=.1):
        for _ in range(int(seconds/dt)):
            self.tick(dt)
            if until():
                return True
        return False

    def test_new_orders_refused_during_estop(self):
        self.add_block()
        self.order('estop')
        for a, d in (('rally', {}), ('muster', dict(x=0, y=0)), ('patrol', {}), ('clear', dict(target='H12'))):
            with self.assertRaisesRegex(ValueError, '已急停'):
                self.order(a, **d)

    def test_rally_assigns_each_vehicle(self):
        self.see(1), self.see(2)
        text = self.order('rally', units='g1,g2')
        self.assertEqual({self.m.units[k].mode for k in ('g1', 'g2')}, {'check'})
        self.assertEqual({self.m.units[k].target for k in ('g1', 'g2')}, {'V01', 'V02'})
        self.assertIn('核查 V01', text)
        self.assertEqual(self.m.units['uav'].mode, 'idle')

    def test_rally_box_limits_targets(self):
        self.see(1), self.see(2)
        self.order('rally', x0=-14, y0=0, x1=-1, y1=12)
        modes = {k: self.m.units[k].mode for k in ('g1', 'g2', 'uav')}
        self.assertEqual(modes['uav'], 'patrol')
        self.assertEqual(self.m.targets['V01']['status'], '核查中')
        self.assertEqual(self.m.targets['V02']['status'], '待核查')
        self.assertEqual(self.m.targets['V02']['priority'], '中')

    def test_rally_keeps_inquiry(self):
        self.begin_inquiry()
        self.order('rally')
        self.assertEqual(self.m.units['g1'].mode, 'ask')
        self.assertTrue(self.m.active)

    def test_bad_box(self):
        for box in (dict(x0=0, y0=0, x1=.2, y1=9), dict(x0=0, y0=0, x1=float('nan'), y1=9)):
            with self.assertRaises(ValueError):
                self.order('rally', **box)
        with self.assertRaises(ValueError):
            self.order('rally', units='g9')

    def test_muster_spreads_vehicles(self):
        self.order('muster', x=0, y=0, units='g1,g2')
        a, b = self.m.units['g1'].goal, self.m.units['g2'].goal
        self.assertGreater(dist(a, b), 2.)
        self.assertTrue(self.run_for(40, lambda: all(self.m.units[k].mode == 'idle' for k in ('g1', 'g2'))))

    def test_patrol_clears_buildings_and_finishes(self):
        self.order('patrol')
        u, low = self.m.units['uav'], []
        solid = np.zeros((200, 250), np.float32)
        for x, y, w, d, yaw, h in sorted([*park.obstacles(), *orders.ROOFS], key=lambda o: o[5]):
            orders.footprint(solid, x, y, w, d, yaw, h)

        def step():
            z = self.ros.poses['uav'][2]
            i, j = orders.cell(*u.pos)
            if low or z > 5:
                low.append(z)
                self.assertGreater(z, solid[j, i]+.3, u.pos)
            return u.mode != 'patrol'
        self.assertTrue(self.run_for(150, step))
        self.assertLess(min(low), 5.4)
        self.assertGreater(max(low), 7.5)

    def test_patrol_reports_stillness_only(self):
        self.order('patrol')
        self.run_for(3)
        for _ in range(36):
            self.frame('uav', 4)
        t = self.m.targets['V04']
        self.assertGreaterEqual(t['still']['seconds'], orders.WATCH)
        self.assertEqual(t['priority'], '高')
        self.assertIn('未见位移', t['clue'])
        self.assertFalse(t['confirmed'])
        self.assertNotIn('昏迷', t['clue'])

    def test_lanes_leave_no_gap_at_marker_height(self):
        # 参数取自 park._camera('uav') 与 park._sign 的顶部标记
        fov = float(re.search(r'<horizontal_fov>([\d.]+)', park._camera('uav'))[1])
        sign = park._sign(4, True)
        size = float(re.search(r'<size>([\d.]+)', sign)[1])
        top = float(re.search(r'<pose>\S+ \S+ (\S+)', sign)[1])
        half = (orders.LOW-.16-top)*tan(fov/2)-size/2
        for area in (None, (-10., -8., 3.7, 9.), (0., 0., 5.3, 6.)):
            x0, _, x1, _ = area or (-23., -17.5, 23., 17.5)
            self.m.patrol(self.m.units['uav'], area)
            u = self.m.units['uav']
            xs = sorted({round(p[0], 6) for p in [u.goal, *u.queue]})
            edges = [x0-half, *xs, x1+half]
            for a, b in zip(edges, edges[1:]):
                self.assertLessEqual(b-a, 2*half+1e-6, (area, xs))

    def test_first_glimpse_slows_down(self):
        self.order('patrol')
        self.run_for(3)
        u = self.m.units['uav']
        self.frame('uav', 4)
        self.assertGreater(u.loiter, self.m.t)
        self.assertNotIn('V04', self.m.targets)

    def test_too_few_frames_is_reported(self):
        said, log = [], self.m.log
        self.m.log = lambda kind, text: (said.append(text), log(kind, text))
        self.order('patrol')
        self.run_for(3)
        for _ in range(2):
            self.frame('uav', 4)
        self.assertTrue(self.run_for(150, lambda: self.m.units['uav'].mode != 'patrol'))
        self.assertNotIn('still', self.m.targets['V04'])
        self.assertTrue(any('未能判断' in x and 'V04' in x for x in said))

    def test_moving_marker_is_not_still(self):
        self.order('patrol')
        self.run_for(3)
        x, y = mission.point(self.m.sites[4])
        for i in range(36):
            p = x+i*.02, y
            self.ros.frames['uav'] = self.ros.clock, np.zeros((32, 32), np.uint8), {4: dict(xy=p, raw_xy=p, method='fixture')}
            self.tick()
        self.assertNotIn('still', self.m.targets['V04'])

    def test_clear_moves_block_and_frees_map(self):
        t = self.add_block()
        start = t['x'], t['y']
        self.order('clear', target=t['id'])
        u = next(v for v in self.m.units.values() if v.mode == 'clear')
        self.assertTrue(self.run_for(90, lambda: u.mode != 'clear'))
        self.assertEqual(t['status'], '已移开')
        moved = dist(start, (t['x'], t['y']))
        self.assertAlmostEqual(moved, t['cleared']['moved'], delta=.06)
        self.assertGreaterEqual(moved, 1.1)
        self.assertAlmostEqual(self.ros.poses[t['id']][0], t['x'], delta=.01)
        i, j = orders.cell(*start)
        far = orders.block((t['x'], t['y']), 0.)
        self.assertEqual(bool(self.m.bumper.solids[j, i]), bool(far[j, i]))
        self.assertIsNone(u.push)

    def test_clear_to_chosen_side(self):
        t = self.add_block()
        self.order('clear', target=t['id'], device='g1', x=0, y=4.)
        self.run_for(90, lambda: self.m.units['g1'].mode != 'clear')
        self.assertAlmostEqual(t['y'], 4., delta=.1)
        self.assertAlmostEqual(t['x'], 0., delta=.05)

    def test_estop_freezes_block(self):
        t = self.add_block()
        self.order('clear', target=t['id'])
        u = next(v for v in self.m.units.values() if v.mode == 'clear')
        self.assertTrue(self.run_for(90, lambda: u.push and u.push['phase'] == '推移' and u.push['done'] > .3))
        self.order('estop')
        at = t['x'], t['y'], self.ros.poses[t['id']]
        self.run_for(3)
        self.assertEqual(at, (t['x'], t['y'], self.ros.poses[t['id']]))
        self.assertIsNone(u.push)
        self.assertEqual(t['status'], '道路阻断')
        i, j = orders.cell(t['x'], t['y'])
        self.assertTrue(self.m.bumper.solids[j, i])

    def test_clear_rejects_people(self):
        self.see(1)
        with self.assertRaisesRegex(ValueError, '坍塌障碍'):
            self.order('clear', target='V01')


for name in [n for n in dir(_Base) if n.startswith('test_')]:
    setattr(OrderTests, name, None)
del _Base

if __name__ == '__main__':
    unittest.main()
