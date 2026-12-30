"""编队统一命令、低空巡逻与推移障碍。Mission 的增量能力，只新增动作，不改变原有动作的行为。

所有动作都在 Mission.command 的急停检查之后执行，沿用同一套电量、在线与任务占用规则。
"""
from collections import deque
from math import ceil, atan2, cos, sin, pi, dist, hypot, isfinite

import cv2
import numpy as np

import park
from survey import Bumper, H, W, blank, cell, footprint, inside, norm

# 正在询问、留守、支援或重拍的车辆不会被统一命令打断。
KEEP = ('ask', 'hold', 'support', 'supply', 'photo')
OPEN = ('待核查', '未回应', '待复核', '受阻')
LOW, FAST, LANE = 5.2, 5.6, 5.2     # 低空高度 m、巡逻速度 m/s、航带间距上限 m（须让离地 1.17 m 的标记完整入画）
WATCH, STILL = 2.4, .15             # 观察时长 s、判为无位移的上限 m
REACH, PUSH = .88, .42              # 推板前缘到车体中心 m、推移速度 m/s
SIZE = (2.8, 1.)                    # 障碍平面尺寸，与 park.incident_obstacles 一致
# 碰撞盒之外的屋架，按仿真网格量得。仅用于低空净空，不参与地面规划。
ROOFS = ((12.9, 15.7, 19.6, 6.4, 0., 6.7), (-13.2, 14.4, 19., 3.4, 0., 6.7))


def block(p, yaw, grow=0.):
    mask = blank()
    footprint(mask, *p, SIZE[0]+grow, SIZE[1]+grow, yaw)
    return mask


class Orders:
    def box(self, d):
        if d.get('x0') is None:
            return None
        a, b, c, e = (float(d[k]) for k in ('x0', 'y0', 'x1', 'y1'))
        if not all(map(isfinite, (a, b, c, e))):
            raise ValueError('选区坐标无效')
        a, c = sorted((max(-24., min(24., a)), max(-24., min(24., c))))
        b, e = sorted((max(-19., min(19., b)), max(-19., min(19., e))))
        if c-a < 1 or e-b < 1:
            raise ValueError('选区太小，请重新框选')
        return a, b, c, e

    def crew(self, d):
        names = str(d.get('units') or 'g1,g2,uav').split(',')
        if any(k not in self.units for k in names):
            raise ValueError('设备编号有误')
        team = [self.units[k] for k in dict.fromkeys(names)]
        team = [u for u in team if u.online and u.battery >= 15]
        if not team:
            raise ValueError('没有电量达到 15% 的在线设备')
        return team

    def unified(self, a, d):
        if a == 'patrol':
            u = self.units['uav']
            if not u.online or u.battery < 15:
                raise ValueError('无人机离线或电量不足 15%')
            area = self.box(d)
            self.patrol(u, area)
            return '无人机开始低空巡逻'+('选定区域' if area else '全园区')
        return getattr(self, a)(d)

    # 紧急救援 ----------------------------------------------------------------
    def rally(self, d):
        area, team = self.box(d), self.crew(d)
        within = lambda p: area is None or area[0] <= p[0] <= area[2] and area[1] <= p[1] <= area[3]
        ground = [u for u in team if not u.air]
        kept = [u for u in team if u.mode in KEEP]
        free = []
        for u in ground:
            t = self.targets.get(u.target)
            if u in kept:
                continue
            if u.mode == 'check' and t and within((t['x'], t['y'])):
                kept.append(u)
                continue
            self.release(u)
            self.idle(u, '紧急救援 · 等待分派')
            u.pause, u.auto = False, True
            free.append(u)
        people = [t for t in self.targets.values() if t['kind'] in ('victim', 'signal') and not t['rejected']
                  and not t['retake'] and t['status'] in OPEN and within((t['x'], t['y']))]
        for t in people:
            t.update(priority='高', status='待核查', assigned='')
        self.auto = True
        self.dispatch_units = {u.id for u in ground}
        self.dispatch_area = area
        self.team_supply = len(ground)==2
        said = [u.name+'保持'+u.task for u in kept]
        todo = sorted(people, key=lambda t: min([dist(u.pos, (t['x'], t['y'])) for u in free] or [0]))
        for t in todo:
            for u in sorted(free, key=lambda u: dist(u.pos, (t['x'], t['y']))):
                if self.assign(t, u):
                    free.remove(u)
                    said.append(u.name+'核查 '+t['id'])
                    break
        for i, u in enumerate(free):
            u.queue = self.legs(u, area, i, len(free))
            u.explored.clear()
            u.task = '紧急救援 · 搜索'+('选区' if area else '园区')
            said.append(u.name+'搜索'+('选区' if area else '园区'))
        air = next((u for u in team if u.air), None)
        if air and air not in kept:
            air.pause = False
            self.patrol(air, area)
            said.append('无人机低空巡逻')
        text = '紧急救援 · '+'，'.join(said)
        self.log('task', text)
        return text

    def legs(self, u, area, i, n):
        """把选区切成等宽的几份，每车一份，只保留当前地图上走得通的点。"""
        x0, y0, x1, y1 = area or (-23., -18., 23., 18.)
        left = sum(1 for v in self.units.values() if not v.air and v.pos[0] < u.pos[0]) if n > 1 else 0
        k = min(n-1, left if n > 1 else i)
        a, b = x0+(x1-x0)*k/n, x0+(x1-x0)*(k+1)/n
        cols, rows = max(1, round((b-a)/6)), max(1, round((y1-y0)/6))
        pts = [(a+(b-a)*(c+.5)/cols, y0+(y1-y0)*(r+.5)/rows) for c in range(cols) for r in range(rows)]
        route, at = deque(), u.pos
        while pts and len(route) < 9:
            p = min(pts, key=lambda q: dist(q, at))
            pts.remove(p)
            if self.survey.route(u.pos, p, max_snap=2.)[0]:
                route.append(p)
                at = p
        return route

    def muster(self, d):
        p = float(d['x']), float(d['y'])
        if not inside(p):
            raise ValueError('目的地超出可通行边界')
        team = self.crew(d)
        ground, kept, said = [u for u in team if not u.air and u.mode not in KEEP], [], []
        mid = [sum(u.pos[i] for u in ground)/len(ground) for i in (0, 1)] if ground else p
        a = atan2(p[1]-mid[1], p[0]-mid[0])+pi/2
        ground.sort(key=lambda u: u.pos[0]*cos(a)+u.pos[1]*sin(a))
        for i, u in enumerate(ground):
            k = (i-(len(ground)-1)/2)*2.4
            q = p[0]+k*cos(a), p[1]+k*sin(a)
            self.navigate(u, q if inside(q) else p, title='前往集结点')
            said.append(u.name)
        for u in team:
            if u.air:
                self.navigate(u, p, title='前往集结点上空')
                said.append(u.name)
            elif u.mode in KEEP:
                kept.append(u.name+'保持'+u.task)
        if not said:
            raise ValueError('所选设备正在询问或支援，请先完成当前任务')
        return '、'.join(said)+'前往集结点'+('。'+'，'.join(kept) if kept else '')

    # 低空巡逻 ----------------------------------------------------------------
    def roof(self):
        if getattr(self, '_roof', None) is None:
            top = np.zeros((H, W), np.float32)
            for x, y, w, d, yaw, h in sorted([*park.obstacles(), *ROOFS], key=lambda o: o[5]):
                footprint(top, x, y, w, d, yaw, h)
            self._roof = cv2.dilate(top, np.ones((13, 13), np.uint8))
        return self._roof

    def patrol(self, u, area=None):
        x0, y0, x1, y1 = area or (-23., -17.5, 23., 17.5)
        n = max(1, ceil((x1-x0)/LANE-1e-6))
        xs = [x0+(x1-x0)*(i+.5)/n for i in range(n)]
        if abs(xs[-1]-u.pos[0]) < abs(xs[0]-u.pos[0]):
            xs.reverse()
        pad = min(2.6, (y1-y0)/2)
        lo, hi = y0+pad, y1-pad
        up = abs(u.pos[1]-lo) <= abs(u.pos[1]-hi)
        legs = []
        for x in xs:
            legs += [(x, lo), (x, hi)] if up else [(x, hi), (x, lo)]
            up = not up
        self.release(u)
        after = list(u.queue) if u.auto and u.mode != 'patrol' else getattr(u, 'after', []) if u.auto else []
        self.set_task(u, 'patrol', legs[0], '低空巡逻 · 观察人员标记')
        u.queue, u.after, u.watched = deque(legs[1:]), after, {}
        self.log('task', f'{u.name}低空巡逻 · 离地 {LOW:g} m，遇建筑自动爬升，{n} 条航带')

    def next_leg(self, u):
        if u.queue:
            u.goal = u.queue.popleft()
            u.path = [u.goal]
            return
        still = [k for k in u.watched if self.targets.get(k, {}).get('still')]
        self.log('task', f'低空巡逻完成 · 观察 {len(u.watched)} 处人员标记，{len(still)} 处未见位移'
                 +('：'+'、'.join(still) if still else ''))
        # 有帧但凑不满观察期的，明确告诉操作员没有结论
        short = [k for k, rows in u.watched.items() if rows and not self.targets.get(k, {}).get('still')]
        if short:
            self.log('alert', '观察画面不足，未能判断有无位移：'+'、'.join(short)+' · 请派车核查')
        u.queue = deque(u.after)
        self.finish(u)

    def level(self, u):
        """低空航线随建筑高度爬升。前方 4 m 内有高物时先升到位再通过。"""
        if u.mode != 'patrol' or u.goal is None:
            return 10., False
        x, y = u.pos
        gap = max(.01, dist(u.pos, u.goal))
        dx, dy = (u.goal[0]-x)/gap, (u.goal[1]-y)/gap
        need = lambda k: self.roof()[cell(max(-24.9, min(24.9, x+dx*k)), max(-19.9, min(19.9, y+dy*k)))[::-1]]
        ahead = [float(need(k*.4)) for k in range(int(min(gap, 4.)/.4)+1)]
        want = max(LOW, max(ahead)+1.2)
        near = max(ahead[:4])+.9
        return want, u.pose[2] < near

    def fly(self, u, dt):
        """巡逻专用运动。返回 True 表示本周期已处理。"""
        want, hold = self.level(u)
        x, y, z, yaw = u.pose
        z += max(-dt*3., min(dt*3.8, want-z))
        if hold:
            self.ros.position(u.id, (x, y, z, yaw))
            return
        gap = dist(u.pos, u.goal)
        if gap < .25:
            self.next_leg(u)
            return
        step = min(FAST*dt, gap)
        self.ros.position(u.id, (x+(u.goal[0]-x)/gap*step, y+(u.goal[1]-y)/gap*step, z, yaw))
        u.path, u.speed = [u.goal, *u.queue], FAST

    def glimpse(self, u, sid):
        """巡逻中第一次瞥见人员标记就减速悬停，等下一帧确认，避免快速掠过漏掉。"""
        t = self.targets.get(sid)
        if sid not in u.watched and (not t or not t.get('still') and t['status'] in (*OPEN, '核查中')):
            u.loiter = max(u.loiter, self.t+1.)

    def watch(self, u, t, ts, raw):
        """悬停观察。只报告标记在观察期内有没有位移，不推断生命状态。"""
        sid = t['id']
        if t.get('still') or t['status'] not in (*OPEN, '核查中'):
            return
        if sid not in u.watched:
            u.watched[sid] = []
            u.loiter = self.t+WATCH+1.6
        rows = u.watched[sid]
        if rows is None:
            return
        rows.append((ts, *raw))
        span = ts-rows[0][0]
        if span < WATCH or len(rows) < 6:
            return
        half = len(rows)//2
        a, b = ([sum(r[i] for r in part)/len(part) for i in (1, 2)] for part in (rows[:half], rows[half:]))
        drift = hypot(a[0]-b[0], a[1]-b[1])
        u.watched[sid] = None
        u.loiter = 0.
        if drift > STILL:
            self.log('sensor', f'{sid} 低空观察 {span:.1f} 秒，标记有位移 {drift:.2f} m')
            return
        t['still'] = dict(seconds=round(span, 1), drift=round(drift, 3), frames=len(rows), at=self.elapsed())
        t['priority'] = '高'
        t['clue'] = ('观察期内无位移，询问无回应，请优先人工核查' if t['status'] == '未回应' else
                     f'低空观察 {span:.1f} 秒未见位移，待地面询问')
        self.log('alert', f'{sid} 低空观察 {span:.1f} 秒未见位移 · 已提为高优先，请派车询问')
        # Observation alone never authorizes a ground dispatch.

    # 推移障碍 ----------------------------------------------------------------
    def rebuild(self, skip=''):
        self.bumper = Bumper(park.obstacles())
        for s in self.sites.values():
            if s['id'] == skip:
                continue
            for x, y, w, h, yaw, _ in park.incident_obstacles(s['kind'], s['x'], s['y'], s['yaw']):
                footprint(self.bumper.solids, x, y, w, h, yaw)

    def navigable(self, known, p, yaw):
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        return int(np.count_nonzero(cv2.dilate(known | block(p, yaw), k) == 0))*.04

    def shove_plan(self, t, units, dest=None):
        p, yaw = (t['x'], t['y']), t['yaw'] or 0.
        # 已知障碍里去掉它自己，才能评估移走之后的通行面积。
        known = np.uint8(self.survey.fused == 3)
        known[block(p, yaw, 1.2) > 0] = 0
        solid = Bumper(park.obstacles()).solids
        keep = [(s['x'], s['y']) for s in self.sites.values() if s['id'] != t['id']]
        keep += [(v['x'], v['y']) for v in self.targets.values() if v['id'] != t['id'] and not v['rejected']]
        now, best = self.navigable(known, p, yaw), None
        for k in range(4):
            a = yaw+k*pi/2
            half = SIZE[k % 2]/2
            if dest:
                want = (dest[0]-p[0])*cos(a)+(dest[1]-p[1])*sin(a)
                if want < .6:
                    continue
                steps = [min(4., want)]
            else:
                steps = [1.2, 1.6, 2., 2.4, 2.8, 3.2]
            back = half+REACH+.55
            start = p[0]-back*cos(a), p[1]-back*sin(a)
            if not inside(start) or self.bumper.near(start, .42):
                continue
            legs = {}
            for u in units:
                path, cost = self.survey.route(u.pos, start, self.others(u), .7)
                if path:
                    legs[u.id] = path, cost
            if not legs:
                continue
            uid = min(legs, key=lambda i: legs[i][1])
            for far in steps:
                q = p[0]+far*cos(a), p[1]+far*sin(a)
                if not (abs(q[0]) < 23 and abs(q[1]) < 18) or any(dist(q, v) < 2.4 for v in keep):
                    break
                sweep = np.zeros_like(solid)
                for i in range(int(far/.2)+1):
                    sweep |= block((p[0]+min(far, i*.2)*cos(a), p[1]+min(far, i*.2)*sin(a)), yaw, .2)
                if (sweep & (solid | known)).any():
                    break
                gain = self.navigable(known, q, yaw)-now
                score = gain-.25*far-.05*legs[uid][1] if not dest else want-legs[uid][1]*.01
                if best is None or score > best['score']:
                    best = dict(score=score, a=a, far=far, half=half, start=start, unit=uid,
                                path=legs[uid][0], gain=round(gain, 1), to=q)
        return best

    def clear(self, d):
        if d.get('device') not in (None,'','g1','g2'):raise ValueError('清障需指定地面车')
        t = self.targets.get(d.get('target'))
        if not t or t['kind'] != 'block':
            raise ValueError('请选择坍塌障碍')
        if any(u.mode == 'clear' and u.target == t['id'] for u in self.units.values()):
            raise ValueError('已有车辆在清理该障碍')
        want = d.get('device')
        units = [u for u in self.units.values() if not u.air and u.online and not u.pause and u.mode!='clear' and u.battery >= 15
                 and u.mode not in KEEP and (u.id == want if want in ('g1', 'g2') else u.mode in ('idle', 'search', 'lost'))]
        if not units:
            raise ValueError('没有可用的地面车，请等待当前任务完成')
        dest = (float(d['x']), float(d['y'])) if d.get('x') is not None else None
        plan = self.shove_plan(t, units, dest)
        if not plan:
            raise ValueError('该方向推不开，前方有障碍、人员或没有作业位' if dest else '周围没有可推移的空间或作业位')
        u = self.units[plan['unit']]
        self.release(u)
        self.set_task(u, 'clear', plan['start'], '前往清障 '+t['id'], t['id'], plan['path'])
        u.push = dict(plan, phase='', origin=(t['x'], t['y']), done=0.)
        side = '东 东北 北 西北 西 西南 南 东南'.split()[round(plan['a']/(pi/4)) % 8]
        t.update(status='清障中', assigned=u.id)
        text = f"{u.name}清障 {t['id']} · 向{side}推移 {plan['far']:.1f} m"
        self.log('task', text+(f"，预计多出 {plan['gain']:.1f} m² 可通行面积" if plan['gain'] > .5 else ''))
        return text

    def square_up(self, u):
        """到达作业位后先对正，再放下推板。"""
        turn = norm(u.push['a']-u.pose[3])
        if abs(turn) > .03:
            self.ros.position(u.id, (*u.pos, 0., norm(u.pose[3]+max(-.16, min(.16, turn)))))
            return
        u.push.update(phase='放下推板', until=self.t+1.4, at=u.pos)
        u.task = '放下推板 '+u.target

    def step_arm(self,u,want,dt):
        if u.arm_travel is None:return False
        delta=want-u.arm_travel
        if abs(delta)<=.005:return True
        step=min(.10,max(0.,dt)/1.4)
        self.ros.arm(u.id,u.arm_travel+max(-step,min(delta,step)))
        return False

    def shove(self, u, dt):
        """沿直线推移。每一步都检查障碍前方，遇阻就停在原处并收回。"""
        job, t = u.push, self.targets[u.target]
        a, c, s = job['a'], cos(job['a']), sin(job['a'])
        # 以原始障碍中心为零点，沿推移方向的车体坐标
        along = (u.pos[0]-job['origin'][0])*c+(u.pos[1]-job['origin'][1])*s
        face = -(job['half']+REACH)
        move = lambda k: self.ros.position(u.id, (job['origin'][0]+k*c, job['origin'][1]+k*s, 0., norm(a)))
        powered=hasattr(self.ros,'arm')
        if powered and u.arm_travel is None:
            self.halt('推板关节反馈中断')
            return
        if job['phase'] == '放下推板':
            if self.t>job['until']+6:
                self.halt('推板伸出超时，已停止清障')
                return
            if (self.step_arm(u,1.,dt) if powered else self.t >= job['until']):
                job['phase'] = '推移'
                u.task = '推移障碍 '+t['id']
            return
        if job['phase'] == '推移':
            if powered and u.arm_travel<.995:
                self.halt('推板未到位')
                return
            if hasattr(self.ros,'blocks'):
                actual=self.ros.blocks.get(t['id'])
                expected=(t['x'],t['y'])
                if actual is None or dist(actual,expected)>.008:
                    since=job.setdefault('awaiting',self.t)
                    if self.t-since>2.:
                        self.halt('障碍位姿未确认，清障已暂停')
                    elif self.t-since>.3:
                        self.ros.position(t['id'],(*expected,0.,t['yaw'] or 0.))
                    return
                job.pop('awaiting',None)
            gone = max(0., along-face)
            aim = min(job['far'], gone+PUSH*dt if along >= face-.02 else 0.)
            if along < face-.02:
                move(min(face, along+PUSH*dt))
                u.speed = PUSH
                return
            q = job['origin'][0]+aim*c, job['origin'][1]+aim*s
            hit = (block(q, t['yaw'] or 0.) & job['solid']).any()
            crowd = any(dist(q, v.pos) < 2.1 for v in self.units.values() if not v.air and v is not u)
            if hit or crowd or job['done']>=job['far']-.001:
                job['retract_at']=self.t
                job.update(phase='收回推板', blocked='前方受阻' if hit or crowd else '')
                u.task = '收回推板 '+t['id']
                self.settle(t)
                return
            move(face+aim)
            self.carry(t, q)
            job['done'], u.speed = aim, PUSH
            return
        if powered and not self.step_arm(u,0.,dt):
            if self.t-job['retract_at']>7:self.halt('推板收回超时')
            return
        if along > face+job['done']-.55:
            move(max(face+job['done']-.56, along-PUSH*dt))
            u.speed = PUSH
            return
        # Count laser returns independently of semantic obstacle masks. A lidar
        # sees obstacle faces, not the centre. Exclude any overlapping footprint.
        laser=np.maximum(self.survey.local['g1'],self.survey.local['g2'])
        before=block(job['origin'], t['yaw'] or 0.)>0
        after=block((t['x'],t['y']), t['yaw'] or 0.,.35)>0
        vacated=before & ~after
        t['laser_check']=dict(at=self.elapsed(),vacated=int(vacated.sum()),
                              free=int(np.count_nonzero(vacated & (laser==2))),
                              stale=int(np.count_nonzero(vacated & (laser==3))),
                              edge_hits=int(np.count_nonzero(after & (laser==3))))
        t['times']['cleared'] = self.elapsed()
        t['cleared'] = dict(device=u.id, moved=round(job['done'], 2), at=self.elapsed())
        t.update(status='已移开' if job['done'] >= .5 else '道路阻断', assigned='',
                 clue=f"已推移 {job['done']:.1f} m"+('，'+job['blocked'] if job['blocked'] else ''))
        self.log('task' if not job['blocked'] else 'alert', f"{u.name}完成清障 {t['id']} · {t['clue']}")
        for v in self.units.values():
            v.replan = 0.
        u.push = None
        u.target = ''
        self.finish(u)

    def carry(self, t, q):
        site = self.site(t['id'])
        old = site['x'], site['y']
        site['x'], site['y'] = q
        t['x'], t['y'] = round(q[0], 3), round(q[1], 3)
        self.ros.position(t['id'], (*q, 0., site['yaw']))
        previous=block(old,site['yaw'],.35)>0
        for grid in self.survey.local.values():
            grid[previous & (grid==3)]=0
        if dist(old, getattr(self, '_drawn', (99, 99))) > .2:
            self._drawn = old
            self.settle(t)

    def settle(self, t):
        """障碍挪动后同步物理占用与地图。旧位置交还给激光重新确认。"""
        self.rebuild()
        # Invalidate stale laser marks from BOTH vehicles over the swept footprint.
        # Rays will mark free space on their next observation, never assume it is clear.
        mask=block((t['x'],t['y']),t['yaw'] or 0.,.35)>0
        self.survey.hits[mask]=0
        for grid in self.survey.local.values():
            grid[mask & (grid==3)]=0
        self.survey.replace_targets(self.targets.values())
