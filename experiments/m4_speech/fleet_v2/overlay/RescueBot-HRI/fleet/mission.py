"""Fleet simulation. All motion decisions and safety state live in this one ROS thread."""
from collections import deque
from math import cos, sin, pi, atan2, dist, isfinite
import time
import re

import park
from survey import Survey, Bumper, norm, inside, cell, circle, footprint
from orders import Orders

HOME = {'g1':(-1.5,-16.),'g2':(1.5,-16.),'uav':(0.,-17.)}
ZONES = {'A':(-8.,4.), 'B':(8.5,6.), 'C':(-5.,-9.), 'D':(5.,-7.)}
# Include the north roof lanes and the west edge. At 10 m AGL the
# camera sees a much narrower strip on a rooftop than on the road.
SWEEP = {'uav':[(-6,-9),(7,-9),(18,-8),(18,2),(18,12),(21,17),(3,17),
                 (3,12),(7,12),(7,2),(-6,2),(-6,12),(-4,17),(-22,17),
                 (-22,8),(-18,8),(-18,2),(-18,-9)],
         'g1':[(-4,-8),(-3,1),(-9,4),(-15,10),(-18,-1)],
         'g2':[(3,-8),(3,1),(9,6),(14,9),(19,1)]}
NAMES = {'uav':'侦察无人机','g1':'一号搜救车','g2':'二号搜救车'}
LABEL = {'idle':'待命','search':'搜索','goto':'导航','check':'核查','ask':'询问','supply':'取物资',
         'support':'支援','hold':'留守','home':'返航','survey':'观察','lost':'受阻','photo':'重拍','patrol':'低空巡逻','clear':'清障'}
PROFILES = {'V01':'normal','V02':'group','V03':'injured','V04':'silent'}


def point(t):
    return t['x'],t['y']


def sector(p):
    return ('AB' if p[1]>=0 else 'CD')[int(p[0]>=0)]


def offset(p,a,r):
    return p[0]+r*cos(a),p[1]+r*sin(a)


def needs_help(text):
    # Negate the specific observation only. A second person may need assistance.
    local = re.sub(r'(?:没有人|没人|没有|没|并未|未|并无|无)(?:明显|严重)?(?:受伤|被压|流血|被困|困住|受困)', '', text)
    local = re.sub(r'(?:不需要|不用|无需|不必|没必要|没有请求)(?:紧急)?(?:救命|支援|救援)|(?:不是|并非)(?:动不了|不能动|无法移动)', '', local)
    return bool(re.search(r'受伤|动不了|还有(?:[一二三四五六七八九十两几\d]+个?人|人(?:受困|被困|求救))|被压|流血|救命|困住|无法移动|被困|不能动|需要支援|需要救援',local))



def meters(origin,path):
    return sum(dist(a,b) for a,b in zip([origin]+path,path))


class Unit:
    def __init__(self,k,pose):
        self.id=k
        self.name=NAMES[k]
        self.air=k=='uav'
        self.pose=pose
        self.mode='idle'
        self.task='基地待命'
        self.battery=100.
        self.trail=deque(maxlen=400)
        self.online=True
        self.pause=False
        self.auto=False
        self.path=[]
        self.target=''
        self.goal=None
        self.speed=0.
        self.queue=deque()
        self.explored=[]
        self.replan=self.arrived=self.distance=self.last_block=self.retry=0.
        self.fail=0
        self.resume_goal=None
        self.loiter=0.
        self.push=None
        self.arm_travel=None
        self.after=[]
        self.watched={}

    @property
    def pos(self):
        return self.pose[:2]

    def state(self,locked):
        state='故障' if not self.online else '急停' if locked else '暂停' if self.pause else LABEL[self.mode]
        return dict(id=self.id,name=self.name,x=round(self.pos[0],2),y=round(self.pos[1],2),
                    z=round(self.pose[2],2),yaw=round(self.pose[3],3),online=self.online,
                    speed=round(self.speed,2),zone=sector(self.pos),state=state,task=self.task,
                    trail=list(self.trail),path=self.path,battery=round(self.battery,1),
                    target=self.target,distance=round(self.distance,1),
                    arm=(self.push or {}).get('phase',''),arm_travel=self.arm_travel)


class Mission(Orders):
    def __init__(self,ros,send):
        self.ros,self.send=ros,send
        self.t=self.last=self.begin=time.monotonic()
        self.sim=ros.clock
        self.beat=self.t
        self.estop=False
        self.reason=''
        self.selected='g1'
        self.team_supply=False
        self.dispatch_units=None
        self.dispatch_area=None
        self.units={k:Unit(k,ros.poses[k]) for k in HOME}
        self.survey=Survey()
        self.bumper=Bumper(park.obstacles())
        self.targets={}
        self.sites={}
        self.next_tag=12
        self.hits={}
        self.seen={}
        self.close_view={}
        self.active=None
        self.seq=0
        self.auto=False
        self.pending={}
        self.decisions=deque(maxlen=8)
        self.photo_seq=0
        self.detected_at={}
        self.sample_count={}
        self.last_plan=0.
        self.log('system','地震工业园已接入 · 两辆地面车独立扫描，无人机待命')
        for i in park.sites():
            i['kind']='victim' if i['id'].startswith('V') else 'hazard'
            i['profile']=PROFILES.get(i['id'],'normal')
            self.register(i)

    def log(self,kind,text):
        self.send('log',kind=kind,text=text)

    def register(self,item):
        sid=item['id']
        n=int(sid[1:])+(9 if sid in ('H01','H02') else 0)
        self.sites[n]=item
        for x,y,w,h,yaw,_ in park.incident_obstacles(item['kind'],*point(item),item['yaw']):
            footprint(self.bumper.solids,x,y,w,h,yaw)
        if item['kind'] in ('block','fire','hazard') and n>=12:
            self.discover(item,'演练注入')
        if item.get('signal'):
            self.discover(item,'求救信号',signal=True)

    def poses(self):
        return [dict(id=u.id,x=round(u.pos[0],3),y=round(u.pos[1],3),z=round(u.pose[2],3),
                     yaw=round(u.pose[3],4),arm_travel=u.arm_travel) for u in self.units.values()]

    def snapshot(self):
        u=list(self.units.values())
        mode='全局急停' if self.estop else '询问中' if self.active else (
            '联合搜救' if any(v.auto for v in u) else '任务执行' if any(v.mode!='idle' for v in u) else '待命')
        raster=self.survey.packed()
        if hasattr(self.ros,'height'):raster.update(self.ros.height.packed())
        fires=[]
        for n,(_,_,z,size) in park.FIRES.items():
            sid=f'F{n-44:02d}'
            t=self.targets.get(sid)
            fires.append(dict(id=sid,x=t['x'] if t else None,y=t['y'] if t else None,
                              z=z if t else None,size=size if t else None,detected=bool(t)))
        blocks={}
        for sid,p in getattr(self.ros,'blocks',{}).items():
            if self.targets.get(sid,{}).get('kind')=='block':
                blocks[sid]=[round(x,4) for x in p]
        return dict(blocks=blocks,scene=dict(fires=fires),ready=self.ros.fresh(),mode=mode,elapsed=int(self.t-self.begin),estop=self.estop,
                    can_reset=self.can_reset(),reason=self.reason,selected=self.selected,
                    devices=[v.state(self.estop) for v in u],targets=list(self.targets.values()),
                    map=raster,coverage=self.survey.coverage,decisions=list(self.decisions),
                    sim_time=getattr(self.ros,'sim_clock',None))

    def elapsed(self):
        return round(self.t-self.begin,3)

    def can_reset(self):
        healthy=not hasattr(self.ros,'arm_feedback') or all(
            u.air or not u.online or u.arm_travel is not None for u in self.units.values())
        return (self.estop and healthy and self.t-self.beat<1.5 and self.ros.fresh()
                and all(x.speed==0 for x in self.units.values()) and self.t-self.locked_at>.5)

    def clear_inquiry(self):
        if self.active:
            t=self.targets[self.active[0]]
            t.update(status='待核查',assigned='',clue='会话中断，等待重新核查')
            self.active=None
            self.send('cancel')

    def stop_dispatch(self):
        self.auto=False
        self.team_supply=False
        self.dispatch_units=self.dispatch_area=None
        for site in self.pending.values():
            site['defer']=True

    def halt(self,reason):
        if self.estop:return
        self.estop=True
        if hasattr(self.ros,'freeze'):self.ros.freeze()
        self.locked_at=self.t
        self.reason=reason
        self.stop_dispatch()
        self.clear_inquiry()
        for u in self.units.values():
            self.release(u)
            u.auto=u.pause=False
            self.idle(u,'急停后请重新派单')
        self.log('alert','全局急停 · '+reason)
        self.send('cancel')
        # The command acknowledgement must never race the next periodic state.
        self.send('state',data=self.snapshot())

    def release(self,u):
        if u.target and u.target in self.targets:
            t=self.targets[u.target]
            if u.mode=='photo':
                t['retake']=False
            if self.active and self.active[1]==u.id:
                self.clear_inquiry()
            if t.get('assigned')==u.id and t['status'] in ('核查中','待核查','询问中'):
                t.update(assigned='',status='待核查')
            if t.get('support')==u.id and t['status']=='支援中':
                t.update(support='',status='待支援')
            if u.mode=='clear' and t['status']=='清障中':
                self.settle(t)
                t.update(assigned='',status='道路阻断')
        u.push=None
        u.target=''
        u.resume_goal=None

    def idle(self,u,text='等待调度'):
        u.mode,u.task,u.target='idle',text,''
        u.path=[]
        u.goal=None
        u.speed=u.arrived=0.

    def set_task(self,u,mode,goal,text,sid='',path=None):
        u.mode,u.goal,u.task,u.target=mode,goal,text,sid
        u.path=list(path or [])
        u.replan=self.t+1 if path else 0.
        u.speed=u.arrived=u.fail=0
        u.pause=False
        u.retry=0

    def finish(self,u):
        if u.resume_goal:
            p,title=u.resume_goal
            u.resume_goal=None
            self.set_task(u,'goto',p,title)
        else:
            self.idle(u,'继续搜索' if u.auto else '任务完成')

    def navigate(self,u,goal,mode='goto',title='定点导航'):
        if not inside(goal):
            raise ValueError('目的地超出可通行边界')
        if u.mode=='ask':
            raise ValueError('请先完成当前人员询问')
        self.release(u)
        u.auto=False
        self.set_task(u,mode,goal,title)
        self.log('task',u.name+' · '+title)

    def order(self,d):
        try:
            result=self.command(d)
        except (KeyError,ValueError,TypeError,OverflowError) as e:
            result='未执行 · '+str(e)
            self.log('alert',result)
        if d.get('request'):
            self.send('result',request=d['request'],text=result or '已受理',
                      ok=not (result or '').startswith('未执行'))

    def command(self,d):
        a=d['action']
        if a=='heartbeat':
            self.beat=time.monotonic()
            return
        if a=='estop':
            self.halt('操作员急停')
            return
        if a=='answer':
            self.answer(d)
            return
        if a=='reset':
            if d.get('confirm') is not True or not self.can_reset():
                raise ValueError('请检查实时传感器、心跳和停稳状态，再人工确认复位')
            self.stop_dispatch()
            self.estop=False
            self.reason=''
            self.log('system','已人工复位 · 设备待命，原任务不会自动恢复')
            return
        dev=d.get('device') or self.selected
        team=list(self.units.values()) if dev=='all' else [self.units[dev]]
        u=team[0]
        sid=d.get('target','')
        target=self.targets.get(sid)
        if a=='select' and len(team)==1:
            self.selected=u.id
            self.log('system','当前控制 · '+u.name)
            return
        if a=='status':
            text='，'.join(f'{v.name}电量{int(v.battery)}%，{v.state(self.estop)["state"]}' for v in team)
            if target:
                text=f"{sid}，{target['status']}。{target['clue']}"
            elif d.get('subject')=='victims':
                people=[t for t in self.targets.values() if t['kind']=='victim' and not t.get('rejected')]
                silent=[t['id'] for t in people if t['status']=='未回应']
                text=f"已发现 {len(people)} 处人员标记，{len(silent)} 处未回应。"+'，'.join(silent)
            self.log('system',text)
            return text
        if a in ('confirm','reject','reopen','retake'):
            return self.review(a,target)
        if a=='inject':
            return self.inject(d)
        if a in ('fault','restore'):
            if len(team)!=1:raise ValueError('请指定一台设备')
            self.release(u)
            self.idle(u)
            u.online=a=='restore'
            u.pause=False
            u.auto=self.auto and u.online and not self.estop
            self.log('alert',u.name+(' 已恢复' if u.online else ' 模拟故障 · 停止当前任务并释放派单'))
            return
        if self.estop:
            raise ValueError('已急停，请人工复位')
        if a in ('rally','muster','patrol','clear'):
            return self.unified(a,d)
        if a in ('goto','support','start') and len(team)==1 and u.battery<15:
            raise ValueError('电量不足 15%，请先返航补能')
        if a in ('goto','support') and dev=='all':
            raise ValueError('请指定一台设备')
        if a in ('goto','support') and sid and (not target or target.get('rejected')):
            raise ValueError('目标不存在或已驳回，请先复开')
        if a in ('goto','support') and target and target.get('retake'):
            raise ValueError('请等待重拍结束')
        if a=='prioritize':
            for t in self.targets.values():
                if not t.get('retake') and t['status'] in ('未回应','待核查','疑似','待复核','受阻') and t['kind'] in ('victim','signal'):
                    t.update(priority='高',status='待核查',assigned='')
            self.auto=True
            self.dispatch_units=self.dispatch_area=None
            self.log('task','优先核查未回应人员')
            return
        if not any(v.online for v in team):
            raise ValueError('设备离线，请先修复故障')
        if a=='start':
            if not any(v.online and v.battery>=15 for v in team):
                raise ValueError('没有电量达到 15% 的在线设备')
            self.auto=True
            if dev=='all' or not self.team_supply:
                self.dispatch_area=None
                self.dispatch_units=None if dev=='all' else {dev}
            if dev=='all':self.team_supply=True
            for v in team:
                if not v.online or v.battery<15:continue
                v.auto=True
                v.pause=False
                if v.mode in ('check','ask','support','hold','supply','photo','clear'):continue
                self.idle(v)
                v.queue=deque(SWEEP[v.id])
                v.explored.clear()
            self.log('task','启动联合搜救 · 空中分带侦察，地面分区搜索' if dev=='all' else u.name+'开始搜索')
            return
        if a=='return' and dev=='all':
            self.stop_dispatch()
            self.clear_inquiry()
        for v in team:
            if not v.online:continue
            if a in ('goto','support') and v.mode in ('ask','hold','support','supply','photo'):
                raise ValueError('当前有询问、重拍或支援任务，请先完成或人工返航')
            if a=='pause':
                if v.push and not v.pause:v.push['paused_at']=self.t
                v.pause=True
                v.speed=0.
                self.log('task',v.name+'暂停')
            elif a=='resume':
                if v.push and 'paused_at' in v.push:
                    elapsed=self.t-v.push.pop('paused_at')
                    for timer in ('until','retract_at','awaiting'):
                        if timer in v.push:v.push[timer]+=elapsed
                v.pause=False
                v.replan=0.
                self.log('task',v.name+'继续')
            elif a=='return':
                if v.mode=='ask':self.clear_inquiry()
                self.release(v)
                v.auto=False
                self.set_task(v,'home',HOME[v.id],'返回救援基地')
                self.log('task',v.name+'返航')
            elif a=='goto':
                if dev=='all':raise ValueError('定点任务请指定一台设备')
                if target:
                    if v.air:self.navigate(v,point(target),title='侦察 '+sid)
                    elif target['kind'] in ('victim','signal'):
                        if not self.assign(target,v):raise ValueError('当前无法派往该目标')
                    else:self.navigate(v,offset(point(target),0,3.),title='前往风险点附近')
                elif d.get('zone') in ZONES:
                    zone=d['zone']
                    self.navigate(v,ZONES[zone],title='前往 '+zone+' 区')
                else:
                    self.navigate(v,(float(d['x']),float(d['y'])))
            elif a=='support':
                peer=self.units.get(d.get('peer'))
                if v.air:raise ValueError('物资支援需要地面车')
                if peer and not target:target=self.targets.get(peer.target)
                if not target and peer and peer.id!=v.id:
                    self.navigate(v,offset(peer.pos,peer.pose[3]+pi,2.2),title='支援'+peer.name)
                elif not target or not self.support(target,v):
                    raise ValueError('请选择可支援的人员和另一台可用地面车')
            else:
                raise ValueError('未识别的调度操作')

    def inject(self,d):
        kind=d['kind']
        if kind not in ('victim','signal','fire','hazard','block'):
            raise ValueError('未知演练类型')
        p=float(d['x']),float(d['y'])
        if self.next_tag>=45:raise ValueError('本轮标记已用完')
        radius={'block':1.4,'fire':1.9,'hazard':1.4}.get(kind,1.35)
        if not inside(p) or self.bumper.near(p,radius) or any(dist(p,v.pos)<radius+1.1 for v in self.units.values()):
            raise ValueError('距墙体、障碍或设备过近，请换一处空地')
        if any(dist(p,point(v))<radius+1 for v in self.pending.values()):
            raise ValueError('该处正在布置')
        victim=kind in ('victim','signal')
        sid=('V' if victim else 'H')+str(self.next_tag)
        self.next_tag+=1
        yaw=atan2(-p[1],-p[0])
        if victim:
            angles=[yaw+k*pi/4 for k in range(8)]
            yaw=next((ang for ang in angles if not self.bumper.near(offset(p,ang,1.8),.8)),None)
            if yaw is None:raise ValueError('目标周围没有询问站位')
        item=dict(id=sid,kind='victim' if victim else kind,signal=kind=='signal',
                  x=p[0],y=p[1],yaw=0 if kind=='block' else yaw,profile=d.get('profile','normal'),
                  reply=str(d.get('reply',''))[:90])
        item['defer']=self.estop
        self.pending[sid]=item
        self.ros.spawn(item)
        return '正在布置 '+sid

    def discover(self,item,source,signal=False):
        sid=item['id']
        risk=item['kind']!='victim'
        title={'block':'道路阻断','fire':'火灾风险','hazard':'危险区域'}.get(item['kind'],'疑似被困人员')
        if signal:title='收到求救信号'
        p=point(item)
        if signal:p=offset(p,item['yaw'],.95)
        t=self.targets[sid]=dict(id=sid,kind='signal' if signal else item['kind'],x=p[0],y=p[1],
            status=title if risk else '待核查',priority='高' if risk or signal else '中',source=source,
            yaw=item['yaw'] if item['kind']=='block' else None,assigned='',clue='坐标为求救信号估计位置' if signal else '',confirmed=False,
            rejected=False,retake=False,evidence={},times={'found':self.elapsed()})
        if not signal:self.survey.add(item)
        self.log('alert' if risk or signal else 'sensor',f'{source} · {sector(p)}区 {title} {sid}')
        if risk:
            for u in self.units.values():u.replan=0
            self.log('task','已更新禁行区，重新计算地面路线')
        elif signal and not self.estop and not item.get('defer'):
            self.auto=True

    def review(self,action,t):
        if not t or t['kind'] not in ('signal','victim'):
            raise ValueError('请先选择人员标记或求救信号')
        sid=t['id']
        if action=='reopen':
            if not t['rejected']:raise ValueError('目标未被驳回')
            t.update(confirmed=False,rejected=False,status='待复核',assigned='',support='')
            self.log('task',sid+' 已复开，请重新指定核查设备')
            return
        if t['rejected']:raise ValueError('已驳回，需先复开')
        if action=='reject':
            if t['status'] in ('已回应','未回应','已支援'):
                t['previous_result']=t['status']
            for u in self.units.values():
                if u.target==sid:
                    self.release(u)
                    self.idle(u,'该目标已驳回')
            t.update(rejected=True,confirmed=False,status='已驳回',assigned='',support='',retake=False)
            t['times'].pop('confirmed',None)
            self.log('task',sid+' 已驳回，保留原始证据并停止该目标的派单')
            return
        if t['kind']!='victim' or not t['evidence']:
            raise ValueError('尚无有效视觉证据，不能按人员核查')
        if t['retake']:raise ValueError('正在重拍，请等待结果')
        if action=='confirm':
            t['confirmed']=True
            if t['status']=='待复核' and t.get('previous_result'):
                t['status']=t.pop('previous_result')
            t['times'].setdefault('confirmed',self.elapsed())
            self.log('task',sid+' 已人工核查')
            return
        if self.estop:raise ValueError('已急停，请人工复位')
        if t['status'] in ('询问中','核查中','待支援','支援中'):
            raise ValueError('请先完成该目标的当前任务')
        if not self.assign(t,photo=True):
            raise ValueError(t.get('blocked_reason') or '没有适合重拍的空闲地面车或可用路线')
        return '已请求地面车到场重拍'

    def capture(self,t,u,ts,slot):
        frame=getattr(self.ros,'evidence_frames',{}).get(u.id)
        if not frame or frame[0]!=ts or not frame[1]:return False
        self.photo_seq+=1
        name=f"{t['id']}-{slot}-{self.photo_seq}.jpg"
        self.send('evidence',file=name,jpeg=frame[1],device=u.id)
        t['evidence'][slot]=dict(file=name,device=u.id,at=self.elapsed(),stamp=ts)
        return True

    def detect(self,dev,ts,tags):
        u=self.units[dev]
        if not u.online:return
        for n,obs in tags.items():
            if n in park.FIRES:
                if not u.air:continue
                x,y,_,_=park.FIRES[n]
                site=dict(id=f'F{n-44:02d}',kind='fire',x=x,y=y,yaw=0.)
            else:
                site=self.sites.get(n)
            if not site or site['kind']=='block':continue
            sid=site['id']
            if self.targets.get(sid,{}).get('rejected'):continue
            if ts<=self.detected_at.get((dev,sid),-1):continue
            self.detected_at[dev,sid]=ts
            # Ground truth is used for evaluation only. A failed fix never
            # substitutes the placement coordinates for a visual observation.
            xy,raw=obs.get('xy'),obs.get('raw_xy')
            error=round(dist(raw,point(site)),4) if raw and inside(raw) else None
            valid=bool(xy and inside(xy) and error is not None)
            fused=round(dist(xy,point(site)),4) if valid else None
            self.send('metric',event='fix',device=dev,target=sid,error=error,fused_error=fused,
                      raw_xy=raw,xy=xy,reference=list(point(site)),method=obs.get('method'),
                      reason=obs.get('reason',''),stamp=ts,pose_dt_s=obs.get('pose_dt_s'),
                      reproj_px=obs.get('reproj_px'),spread_m=obs.get('spread_m'),window=obs.get('count'))
            if not valid:continue
            self.sample_count[sid]=self.sample_count.get(sid,0)+1
            when,count=self.hits.get((dev,sid),(-10,0))
            count=count+1 if ts-when<=1 else 1
            self.hits[dev,sid]=ts,count
            if count<2:
                if u.air and u.mode=='patrol' and site['kind']=='victim' and not u.pause:self.glimpse(u,sid)
                continue
            self.seen[dev,sid]=self.t
            close=not u.air and obs.get('range_m',dist(u.pos,xy))<3.4
            if close:self.close_view[dev,sid]=self.t,u.pos
            measured=dict(site,x=xy[0],y=xy[1])
            if sid not in self.targets:
                self.discover(measured,u.name)
                if u.air and u.mode=='search' and site['kind']=='victim':
                    u.loiter=self.t+2.2
                    self.log('sensor','无人机短时悬停确认 '+sid+'，共享位置后继续侦察')
            t=self.targets[sid]
            if u.air and u.mode=='patrol' and site['kind']=='victim' and not u.pause:
                self.watch(u,t,ts,raw)
            signal=t['kind']=='signal'
            if signal:
                t['times'].update(signal=t['times']['found'],found=self.elapsed())
                t.update(kind='victim',clue='',source=u.name,confirmed=False)
                self.log('sensor',u.name+'核实了求救信号 '+sid)
            t['loc']=dict(x=xy[0],y=xy[1],method=obs.get('method'),source='视觉融合',
                          n=self.sample_count[sid],error=fused,spread=obs.get('spread_m'),
                          raw_error=error,reference=list(point(site)),device=dev)
            # Redraw semantic obstacles only after a meaningful change.
            # Small frame-to-frame fluctuations must not reset the stop timer.
            if signal or dist(point(t),xy)>.12:
                t.update(x=xy[0],y=xy[1])
                self.survey.replace_targets(self.targets.values())
                for checker in self.units.values():
                    if checker.mode in ('check','photo') and checker.target==sid:
                        checker.goal=self.approach(t)
                        checker.path=[]
                        checker.replan=checker.arrived=0.
            if 'first' not in t['evidence']:self.capture(t,u,ts,'first')
            if close and t['kind']=='victim':
                if not t.get('visual'):
                    t['visual']=True
                    self.log('sensor',u.name+'已近距识别人员标记 '+sid)
                if u.mode=='photo' and u.target==sid and not u.pause and u.arrived and self.t-u.arrived>=.3:
                    if self.capture(t,u,ts,'close'):
                        t.update(retake=False,confirmed=False)
                        t['times'].pop('confirmed',None)
                        if t['status']=='待核查':t['status']='待复核'
                        self.log('task',sid+' 已更新近距证据，请人工核查')
                        self.finish(u)
                elif 'close' not in t['evidence']:
                    self.capture(t,u,ts,'close')

    def site(self,sid):
        return next(s for s in self.sites.values() if s['id']==sid)

    def approach(self,t,support=False):
        if t['kind']=='signal':return point(t)
        site=self.site(t['id'])
        main=offset(point(t),site['yaw'],1.8)
        if not support:return main
        for a in (-.6,.65,-.86,.86,-1.1,1.1):
            p=offset(point(t),site['yaw']+a,2.8)
            if not self.bumper.near(p,.75) and not self.survey.blocked[cell(*p)[1],cell(*p)[0]]:
                return p
        return offset(point(t),site['yaw']-.6,2.8)

    def others(self,u):
        return [v.pos for v in self.units.values() if not v.air and v!=u]

    def plan(self,t,role,forced=None):
        supply=role=='支援'
        goal=self.approach(t,supply)
        candidates=[]
        paths={}
        for u in self.units.values():
            if u.air:continue
            row=dict(device=u.id,distance=None,battery=round(u.battery,1),score=None)
            candidates.append(row)
            blocked=''
            if not forced and self.dispatch_units is not None and u.id not in self.dispatch_units:
                blocked='本次未选中'
            elif not u.online:blocked='离线'
            elif u.pause:blocked='已暂停'
            elif u.battery<15:blocked='电量低于 15%'
            elif supply and u.id==t.get('assigned'):blocked='原核查车，需另一台支援'
            elif u.mode in ('ask','hold','support','supply','photo'):blocked=LABEL[u.mode]+'中'
            elif u.mode not in ('idle','search') and not (
                    role=='核查' and u.mode=='goto' or u==forced and u.mode in ('lost','goto','home','check')):
                blocked='正在'+LABEL[u.mode]
            if blocked:
                row['reason']=blocked
                continue
            via=HOME[u.id] if supply else goal
            avoid=self.others(u)
            route,cost=self.survey.route(u.pos,via,avoid,1.4 if supply else .7)
            if not route:
                row['reason']='首段无安全路径'
                continue
            distance=meters(u.pos,route)
            if supply:
                rest,extra=self.survey.route(route[-1],goal,avoid)
                if not rest:
                    row['reason']='基地至目标无安全路径'
                    continue
                distance+=meters(route[-1],rest)
                cost+=extra
            power=max(0,60-u.battery)*.12
            busy=7 if u.mode=='goto' else 0
            score=cost+power+busy
            row.update(distance=round(distance,2),score=round(score,2),
                       reason=f'含风险路径 {cost:.1f} + 电量 {power:.1f} + 改派 {busy}')
            if forced and u!=forced:
                row['reason']+=' · 未指定'
                continue
            paths[u.id]=(score,route,distance)
        if not paths:
            t['blocked_reason']='，'.join(NAMES[r['device']]+' '+r['reason'] for r in candidates)
            return None
        key=min(paths,key=lambda k:paths[k][0])
        score,path,length=paths[key]
        u=self.units[key]
        reason=('指定派车' if forced else '可用车中综合代价最低')+(' · 先回基地取物资' if supply else ' · 前往'+role)
        decision=dict(target=t['id'],chosen=key,role=role,reason=reason,eta=round(length/1.45,1),
                      at=self.elapsed(),candidates=candidates)
        self.decisions.append(decision)
        t['dispatch']=decision
        t.pop('blocked_reason',None)
        if role!='重拍':
            previous=t.setdefault('last_dispatch',{}).get(role)
            self.send('metric',event='dispatch',target=t['id'],device=key,role=role,
                      reassigned=bool(previous and previous!=key),decision=decision)
            t['last_dispatch'][role]=key
        self.log('task',f"{u.name} → {t['id']} · {reason} · 预计行驶 {length/1.45:.1f} 秒")
        return u,goal,path

    def assign(self,t,forced=None,photo=False):
        if self.estop or t.get('rejected') or t.get('retake'):return False
        if t.get('status') in ('询问中','支援中','待支援'):return False
        choice=self.plan(t,'重拍' if photo else '核查',forced)
        if not choice:return False
        u,p,path=choice
        if photo:
            t['retake']=True
            self.set_task(u,'photo',p,'补拍近距证据 '+t['id'],t['id'],path)
            return True
        prev=self.units.get(t.get('assigned'))
        if prev and prev!=u and prev.target==t['id']:self.finish(prev)
        if u.mode=='goto' and not forced:u.resume_goal=(u.goal,u.task)
        if u.target and u.target!=t['id']:self.release(u)
        t.update(assigned=u.id,status='核查中')
        t.pop('previous_result',None)
        self.close_view.pop((u.id,t['id']),None)
        self.set_task(u,'check',p,'前往核查 '+t['id'],t['id'],path)
        return True

    def support(self,t,forced=None):
        if self.estop or t.get('rejected') or t.get('retake') or t['kind']!='victim':return False
        if t['status'] not in ('待支援','已回应','未回应','已支援'):return False
        choice=self.plan(t,'支援',forced)
        if not choice:return False
        u,_,path=choice
        self.release(u)
        self.set_task(u,'supply',HOME[u.id],'回基地领取物资 · '+t['id'],t['id'],path)
        t.update(status='支援中',support=u.id)
        self.log('task',u.name+'前往基地取物资，随后支援 '+t['id'])
        return True

    def ask(self,u,t):
        self.seq+=1
        sid=t['id']
        t['times'].setdefault('verified',self.elapsed())
        t['times'].setdefault('asked',self.elapsed())
        self.active=(sid,u.id,self.seq,self.t+18)
        u.mode,u.task='ask','询问 '+sid
        t['status']='询问中'
        self.log('voice',f'{u.name} 已停稳 · 正在询问 {sid}，需要什么帮助？')
        site=self.site(sid)
        self.send('inquiry',target=sid,session=self.seq,profile=site['profile'],reply=site.get('reply',''))

    def answer(self,d):
        if not self.active or self.active[0]!=d['target'] or self.active[2]!=d['session']:return
        sid,dev,_,_=self.active
        u,t=self.units[dev],self.targets[sid]
        self.active=None
        status=d.get('status')
        text=str(d.get('text') or '').strip() if status=='ok' else ''
        t['inquiry_result']=dict(session=d['session'],status=status,at=self.elapsed())
        if not text and status not in ('timeout','timeout_no_response','low_snr_rejected'):
            reason='询问已中断' if status=='cancelled' else '语音服务异常'
            t.update(status='待复核',assigned='',priority='高',clue=reason+'，请检查设备后重新询问')
            self.log('alert',sid+' · '+t['clue'])
            self.finish(u)
            return
        urgent=needs_help(text)
        t['times'].setdefault('answered',self.elapsed())
        t.update(status='待支援' if urgent else '已回应' if text else '未回应',
                 clue=text or '本轮未取得有效回应，待人工核查',priority='高' if urgent else '中')
        if not text and t.get('still'):
            t.update(priority='高',clue='观察期内无位移，询问无回应，请优先人工核查')
        self.log('alert' if urgent else 'voice',sid+' · '+t['clue'])
        if urgent:
            u.mode,u.task='hold','留守 '+sid+'，等待物资'
            self.log('alert',sid+' 有紧急求助线索 · 申请物资支援，请人工核查')
            # Only an operator-authorized team plan may allocate the second
            # vehicle. A reply is evidence, never parsed as an operator order.
            if self.auto and self.team_supply:self.support(t)
        else:
            self.finish(u)

    def schedule(self):
        if not self.auto:return
        waiting=[t for t in self.targets.values() if t['status']=='待支援' and self.team_supply]
        guards=[v for v in self.units.values() if v.mode=='hold' and v.online and not v.pause]
        if len(guards)==2 and waiting:
            # Two simultaneous requests. One vehicle relays both deliveries in turn.
            second=next(v for v in guards if v.id!=waiting[0].get('assigned'))
            self.log('task',second.name+'结束留守，分批运送两处物资')
            self.finish(second)
        for t in waiting:
            if self.t>=t.get('retry_at',0):self.support(t)
        area=self.dispatch_area
        todo=sorted((t for t in self.targets.values() if t['status']=='待核查' and
                     (area is None or area[0]<=t['x']<=area[2] and area[1]<=t['y']<=area[3])),
                    key=lambda t:{'高':0,'中':1,'低':2}[t['priority']])
        for t in todo:
            self.assign(t)
        for u in self.units.values():
            if not u.online or u.pause or not u.auto or u.mode!='idle':continue
            if u.battery<15:
                u.auto=False
                self.set_task(u,'home',HOME[u.id],'低电量返航')
                continue
            if u.queue:
                p=u.queue.popleft()
            elif not u.air and area is None:
                p=self.survey.frontier(-1 if u.id=='g1' else 1,u.pos,u.explored)
            else:
                p=None
            if p:
                u.explored.append(p)
                self.set_task(u,'search',p,sector(p)+' 区'+('空中侦察' if u.air else '探索'))
            else:
                u.auto=False
                self.set_task(u,'home',HOME[u.id],'分区巡查完成 · 返航')
        if not any(u.auto or u.mode!='idle' for u in self.units.values()) and not todo and not waiting:
            self.auto=self.team_supply=False
            self.dispatch_units=self.dispatch_area=None
            self.log('system','本轮调度结束 · 任务记录已保存')
            self.send('archive')

    def arrived_at(self,u):
        if u.mode=='clear':
            self.square_up(u)
            return
        if u.mode in ('check','photo'):
            t=self.targets[u.target]
            p=point(t)
            delta=norm(atan2(p[1]-u.pos[1],p[0]-u.pos[0])-u.pose[3])
            if abs(delta)>.065:
                self.ros.position(u.id,(*u.pos,0.,norm(u.pose[3]+max(-.19,min(.19,delta)))))
                u.arrived=0
                return
            if not u.arrived:u.arrived=self.t
            gap=dist(p,u.pos)
            if u.mode=='photo':
                if self.t-u.arrived>4:
                    self.log('alert',u.target+' 未拍到新证据，保留原记录')
                    t['retake']=False
                    self.finish(u)
                return
            if self.t-u.arrived<.5 or self.active:return
            seen,where=self.close_view.get((u.id,u.target),(-100,u.pos))
            # Keep a short close-range track if the tag fills the camera at rest.
            fresh=self.t-self.seen.get((u.id,u.target),-100)<1.
            tracked=0<=u.arrived-seen<4.2 and dist(where,u.pos)<1.75
            if (fresh or tracked) and t['kind']=='victim' and 1.25<gap<2.38:
                self.ask(u,t)
            elif self.t-u.arrived>3:
                t.update(status='待复核',assigned='',clue='未在询问距离内复核到标记，待人工查看')
                self.log('alert',u.target+' 未复核到正面标志，未发起询问')
                self.finish(u)
            return
        if u.mode=='supply':
            if dist(u.pos,HOME[u.id])>=.5:
                u.path=[]
                u.retry=self.t+1.
                u.task='取货泊位被占用，等待重新进站'
                return
            self.log('task',u.name+'已领取模拟救援物资')
            self.set_task(u,'support',self.approach(self.targets[u.target],True),'运送物资至 '+u.target,u.target)
            return
        if u.mode=='support':
            t=self.targets[u.target]
            t.update(status='已支援')
            t['times'].setdefault('delivered',self.elapsed())
            other=self.units.get(t.get('assigned'))
            if other and other.mode=='hold' and other.target==u.target:self.finish(other)
            self.log('task',u.name+'已交付模拟物资 · '+u.target)
        if u.mode=='home':
            if not u.air and dist(u.pos,HOME[u.id])>=.5:
                u.path=[]
                u.retry=self.t+1.
                u.task='泊位被占用，等待重新进站'
                return
            if u.air and u.pose[2]>.56:
                self.ros.position(u.id,(*u.pos,max(.5,u.pose[2]-.26),u.pose[3]))
                return
            u.auto=False
            self.log('system',u.name+'已返回基地')
            self.idle(u,'基地待命')
            return
        if u.mode=='goto':self.log('task',u.name+'已到达指定位置')
        self.finish(u)

    def fail_route(self,u):
        u.fail+=1
        u.path=[]
        u.speed=0.
        u.retry=self.t+1.2
        if u.fail==1:
            self.log('alert',u.name+'前路受阻 · 正在寻找备选路线')
            air=self.units['uav']
            if air.auto and air.online and air.mode=='search' and not air.pause:
                air.queue.appendleft(air.goal)
                self.set_task(air,'survey',u.pos,'受阻区域空中复查')
                self.log('task','无人机前往受阻区域复查')
        if u.fail<4:return
        self.log('alert',u.name+'未找到安全路径，释放任务')
        if u.mode=='clear':
            self.release(u)
            self.idle(u,'未到达作业位，请重新清障')
            return
        if u.mode=='photo':
            self.targets[u.target]['retake']=False
        if u.mode=='check':
            t=self.targets[u.target]
            t['status']='受阻'
            t['clue']='路径受阻，请重新调度'
            t['assigned']=''
            if self.auto:
                other=self.units['g2' if u.id=='g1' else 'g1']
                if other.mode in ('idle','search'):self.assign(t,other)
        if u.mode in ('support','supply','home','goto'):
            if u.target:self.targets[u.target]['retry_at']=self.t+12
            self.release(u)
            u.auto=False
            self.idle(u,'路线受阻，等待重新指派')
            u.mode='lost'
            return
        self.finish(u)

    def drive(self,u,dt):
        x,y,z,yaw=u.pose
        u.speed=0.
        if not u.online or u.pause or self.estop or u.mode in ('idle','ask','hold') or self.t<u.retry:return
        if not u.air and hasattr(self.ros,'arm') and not (u.push and u.push['phase']):
            if u.arm_travel is None:return
            if u.arm_travel>.005:
                self.step_arm(u,0.,dt)
                return
        if u.mode in ('search','patrol') and self.t<u.loiter:return
        if u.mode=='patrol':
            self.fly(u,dt)
            return
        if u.push and u.push['phase']:
            if 'solid' not in u.push:
                self.rebuild(u.target)
                u.push['solid']=self.bumper.solids
                self.rebuild()
            self.shove(u,dt)
            return
        if u.mode=='home' and u.air and dist(u.pos,u.goal)<.2:
            self.arrived_at(u)
            return
        if u.air and z<9.95:
            self.ros.position(u.id,(x,y,min(10.,z+dt*3.8),yaw))
            return
        if u.goal is None:return
        if u.air:
            u.path=[u.goal]
        elif not u.path or u.replan<=self.t:
            path,_=self.survey.route(u.pos,u.goal,self.others(u),.6 if u.mode in ('check','photo') else 1.4)
            if not path:
                self.fail_route(u)
                return
            u.path=path
            u.replan=self.t+1.05
        while len(u.path)>1 and dist(u.pos,u.path[0])<.23:
            u.path.pop(0)
        p=u.path[0]
        length=dist(p,u.pos)
        if length<.19 and len(u.path)==1:
            self.arrived_at(u)
            return
        angle=atan2(p[1]-y,p[0]-x)
        diff=norm(angle-yaw)
        orientation=yaw if u.air else norm(yaw+max(-2.4*dt,min(2.4*dt,diff)))
        speed=4.1 if u.air else 1.45 if abs(diff)<.5 else .6 if abs(diff)<.95 else 0.
        step=min(speed*dt,length)
        q=offset(u.pos,angle,step)
        if not u.air and step>0:
            if any(dist(q,pt)<.95 and dist(q,pt)<dist(u.pos,pt) for pt in self.others(u)):
                u.replan=0.
                return
            if self.bumper.near(q,.4):
                circle(self.survey.hits,offset(q,angle,.42),.22)
                self.survey.merge()
                self.fail_route(u)
                return
        self.ros.position(u.id,(*q,z,orientation))
        u.speed=speed

    def update(self,now):
        self.t=now
        dt=min(.16,max(0.,self.ros.clock-self.sim))
        self.sim=self.ros.clock
        if not self.ros.fresh():self.halt('传感器数据中断')
        if now-self.beat>3.:self.halt('指挥台连接超时')
        for name,u in self.units.items():
            if not u.air and hasattr(self.ros,'arm_feedback'):
                pos,when=self.ros.arm_feedback.get(name,(None,-100.))
                u.arm_travel=round(pos,4) if pos is not None and now-when<.55 else None
                if u.online and u.arm_travel is None and now-when>2.2:
                    self.halt(u.name+'推板反馈中断')
            pose=self.ros.poses[name]
            travelled=dist(u.pos,pose[:2])
            u.distance+=travelled
            u.pose=pose
            if not u.trail or dist(u.pos,u.trail[-1])>.22:
                u.trail.append([round(x,2) for x in u.pos])
            u.battery=max(0.,u.battery-travelled*(.13 if u.air else .11)-dt*(.035 if u.air and pose[2]>1 else .006))
            if u.battery<12 and u.online and not u.pause and not self.estop and u.mode not in ('home','idle','ask','hold'):
                self.release(u)
                u.auto=False
                self.set_task(u,'home',HOME[name],'低电量返航')
                self.log('alert',u.name+'低电量返航')
            if u.mode=='idle' and dist(u.pos,HOME[name])<.5 and (not u.air or pose[2]<.6):
                u.battery=min(100.,u.battery+dt*1.2)
        while self.ros.spawned:
            item,ok,detail=self.ros.spawned.pop(0)
            self.pending.pop(item['id'],None)
            if ok:
                self.register(item)
                self.log('system',item['id']+' 已加入仿真'+('，等待设备发现' if item['kind']=='victim' and not item['signal'] else ''))
            else:self.log('alert','场景添加失败 '+detail[:90])
        for key,data in self.ros.scans.items():
            if self.units[key].online:self.survey.laser(key,self.units[key].pose,data)
        self.ros.scans.clear()
        for key,(ts,gray,tags) in self.ros.frames.items():
            u=self.units[key]
            if not u.online:continue
            if u.air:
                stamp,pose=getattr(self.ros,'frame_poses',{}).get(key,(ts,u.pose))
                if pose and stamp==ts:self.survey.aerial(pose,gray)
            if not self.estop:self.detect(key,ts,tags)
        self.ros.frames.clear()
        self.survey.merge()
        if self.active and now>=self.active[3]:
            self.send('cancel')
            self.answer(dict(target=self.active[0],session=self.active[2],status='timeout'))
        if self.estop:return
        if self.last_plan<now:
            self.schedule()
            self.last_plan=now+.6
        for u in self.units.values():self.drive(u,dt)
        self.last=now
