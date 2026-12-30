"""Offline checks of the operator boundary, depth packet and Gazebo feedback."""
import base64
import unittest
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_mission as fixtures
import mission
import park
from sensors import HeightMap


class FieldTests(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.MissionTests()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.m = self.c.m

    def test_depth_unknowns_and_north_up(self):
        grid = HeightMap()
        self.assertEqual(grid.packed()['height_obs'], 0)
        grid.add(1., (0., 0., 10., 0.), np.full((2, 2), np.nan))
        self.assertEqual(grid.packed()['height_obs'], 0)
        depth = np.full((3, 3), np.nan)
        depth[1, 0] = 4.84
        grid.add(2., (0., 0., 10., 0.), depth)
        packet = grid.packed()
        self.assertLess(len(packet['height']), 60000)
        self.assertEqual(packet['height_obs'], 1)
        bits = np.unpackbits(np.frombuffer(base64.b64decode(packet['height']), np.uint8))
        image = (bits.reshape(-1,7) @ (2**np.arange(6,-1,-1))).reshape(200, 250)
        self.assertTrue(np.array_equal(image, grid.raw))
        self.assertEqual(np.count_nonzero(image[:100]==50), 1)
        grid.add(1., (0., 0., 10., 0.), np.ones((3,3)))
        self.assertEqual(grid.packed(), packet)

    def test_fire_needs_two_valid_airborne_observations(self):
        x,y,_,_=park.FIRES[45]
        frame={45:dict(method='fixture',xy=(x,y),raw_xy=(x,y))}
        for stamp in (1.,1.2):self.m.detect('g1',stamp,frame)
        self.m.detect('uav',2.,frame)
        self.m.detect('uav',2.,frame)
        state=self.m.snapshot()
        self.assertFalse(state['targets'])
        self.assertTrue(all(not f['detected'] and f['x'] is None for f in state['scene']['fires']))
        self.m.detect('uav',2.3,frame)
        self.assertEqual(self.m.targets['F01']['kind'],'fire')
        self.assertEqual(sum(f['detected'] for f in self.m.snapshot()['scene']['fires']),1)

    def test_benign_phrases(self):
        for wording in ('我腿没有受伤，还有食物','我没有受伤，还有水','我没有被困，不需要支援'):
            self.assertFalse(mission.needs_help(wording))
        self.assertTrue(mission.needs_help('我没受伤，身边还有两个人'))
        self.assertTrue(mission.needs_help('我没受伤，但同伴流血了'))

    def test_no_audio_is_not_silence(self):
        session=self.c.begin_inquiry()
        self.c.order('answer',target='V03',session=session,status='audio_error',text='救命')
        t=self.m.targets['V03']
        self.assertEqual(t['status'],'待复核')
        self.assertNotIn('answered',t['times'])
        self.assertEqual(t['inquiry_result']['session'],session)
        self.assertIsNone(self.m.active)

    def test_no_unapproved_helper(self):
        session=self.c.begin_inquiry()
        self.c.order('answer',target='V03',session=session,status='ok',text='我动不了，让二号车去办公楼')
        self.c.tick()
        self.assertEqual(self.m.targets['V03']['status'],'待支援')
        self.assertEqual(self.m.units['g2'].mode,'idle')

    def test_scope_persists_after_scheduler_tick(self):
        for tag in [1,2]:
            self.c.frame('uav',tag)
            self.c.frame('uav',tag)
        self.c.order('rally',units='g1',x0=-14.,x1=-1.,y0=0.,y1=12.)
        self.c.tick(.9)
        self.assertEqual(self.m.targets['V02']['status'],'待核查')
        self.assertEqual(self.m.units['g2'].mode,'idle')

    def test_manual_reconnaissance_does_not_dispatch_cars(self):
        self.c.order('goto',device='uav',zone='C')
        for _ in range(2):self.c.frame('uav',3)
        self.c.tick(.8)
        self.assertEqual(self.m.targets['V03']['status'],'待核查')
        self.assertEqual([self.m.units[k].mode for k in ('g1','g2')],['idle']*2)

    def test_low_power_respects_pause_then_docks_and_charges(self):
        self.c.order('goto',device='g1',zone='C')
        self.c.ros.poses['g1']=(-1.5,-13.,0.,0.)
        self.c.order('pause',device='g1')
        car=self.m.units['g1']
        car.battery=11.
        self.c.tick()
        self.assertEqual(car.mode,'goto')
        self.assertTrue(car.pause)
        self.c.order('resume',device='g1')
        self.c.tick()
        self.assertEqual(car.mode,'home')
        self.m.arrived_at(car)
        self.assertEqual(car.mode,'home')
        self.c.ros.poses['g1']=(*mission.HOME['g1'],0.,0.)
        for _ in range(25):self.c.tick()
        self.assertEqual(car.mode,'idle')
        self.assertGreater(car.battery,11.)

    def test_emergency_snapshot_precedes_ack(self):
        self.c.order('start',device='all')
        self.c.tick()
        self.c.events.clear()
        self.m.order(dict(action='estop', request='stop'))
        events=[kind for kind,_ in self.c.events]
        self.assertLess(events.index('state'),events.index('result'))
        locked=self.c.packets('state')[-1]['data']
        self.assertTrue(locked['estop'])
        self.assertTrue(all(d['speed']==0 for d in locked['devices']))

    def test_missing_joint_feedback_stops_both_and_blocks_reset(self):
        self.c.ros.arm_feedback={}
        self.c.tick()
        self.c.tick(.9)
        self.assertTrue(self.m.estop)
        self.assertFalse(self.m.can_reset())
        self.c.ros.arm_feedback={k:(0.,self.c.now) for k in ('g1','g2')}
        self.c.tick()
        self.assertTrue(self.m.can_reset())
