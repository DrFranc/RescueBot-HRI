"""Real simulation only. Run from the RescueBot root under runtime/speech/python.exe."""
import os,sys,time,json,base64,math,traceback,threading
from pathlib import Path
root=Path.cwd()
sys.path.insert(0,str(root/'setup'))
import team
team.env()
sys.path.insert(0,str(team.fleet))
import desk
import numpy as np
sys.path.append(str(root/'runtime/gesture/Lib/site-packages'))
import cv2
cv2.setNumThreads(1)
from urllib import request
from http.cookiejar import CookieJar
def exercise(c,url):
    client=request.build_opener(request.ProxyHandler({}),request.HTTPCookieProcessor(CookieJar()))
    with client.open(url,timeout=8) as r:
        origin=r.url.rstrip('/')
        assert b'app.js' in r.read()
    def api(path,data=None):
        req=request.Request(origin+'/api/'+path,json.dumps(data).encode() if data else None,{'Content-Type':'application/json'})
        with client.open(req,timeout=7) as r:return json.loads(r.read())
    def post(action,**kw):
        a=api('cmd',dict(action=action,**kw))
        print(action,a['ok'],a['message'],flush=True)
        if action=='estop':
            assert a['locked']['estop'] and all(u['speed']==0 for u in a['locked']['devices'])
        if not a['ok']: raise RuntimeError(a)
    out=c.run
    frames=out/'replay'
    frames.mkdir()
    status={'op':'warmup'}
    trace=(frames/'observations.jsonl').open('w',encoding='utf-8')
    def dev(s,k):return next(u for u in s['devices'] if u['id']==k)
    def target(s,k):return next((u for u in s['targets'] if u['id']==k),{})
    def recorder():
        current=None; video=None
        while not c.done.wait(.18):
            op=status['op']
            if op=='warmup' or len(c.frames)<3:continue
            if current!=op:
                if video:video.release()
                current=op
                video=cv2.VideoWriter(str(frames/(op+'.mp4')),cv2.VideoWriter_fourcc(*'mp4v'),5,(1200,384))
                if not video.isOpened():raise RuntimeError('video codec')
            s=c.state
            view=np.zeros((384,1200,3),np.uint8)
            for i,k in enumerate(('uav','g1','g2')):
                pic=cv2.imdecode(np.frombuffer(c.frames[k],dtype=np.uint8),1)
                u=dev(s,k)
                view[42:342,i*400:i*400+400]=cv2.resize(pic,(400,300))
                cv2.putText(view,f"{k}   x={u['x']:.2f} y={u['y']:.2f} h={u['z']:.2f}",(400*i+8,367),0,.56,(250,248,230))
            cv2.putText(view,f"RescueBot  /  Gazebo RGB  |  {op}   sim={s.get('sim_time',0):.2f}s    estop={s['estop']}    arm={dev(s,'g1').get('arm_travel','-')}",(12,28),0,.68,(120,232,255))
            video.write(view)
        if video:video.release()
    worker=threading.Thread(target=recorder,daemon=True)
    worker.start()
    def until(check,seconds=65):
        end=time.monotonic()+seconds
        while time.monotonic()<end and not c.done.is_set():
            s=api('state')
            if s['devices']:
                h=target(s,'H12')
                row=dict(at=time.monotonic(),op=status['op'],t=s.get('sim_time'),coverage=s['coverage'],
                    devices=[{k:u[k] for k in ['id','x','y','z','state','arm','arm_travel','speed'] if k in u} for u in s['devices']],
                    targets=[(t['id'],t['status'],t.get('still')) for t in s['targets']],block=[h.get('x'),h.get('y')],physics=s.get('blocks'),ready=s['ready'])
                if h:
                    row['laser_check']=h.get('laser_check')
                    m=base64.b64decode(s['map']['grid'])
                    row['old_new']=[m[round((20-y)*5-.5)*250+124] for y in (-10.,-7.6)]
                if s['map'].get('height'):
                    row['height_bytes']=len(s['map']['height'])
                    row['height_obs']=s['map'].get('height_obs')
                print(json.dumps(row,ensure_ascii=False),file=trace,flush=True)
            if check(s):return s
            if s.get('estop') and status['op'] not in ('armstop','rally','locked'):
                raise RuntimeError(s['reason'])
            time.sleep(.14)
        raise TimeoutError((status,s.get('mode'),s.get('reason'),[(d['id'],d['task']) for d in s['devices']]))
    def span(sec):
        deadline=time.monotonic()+sec
        return until(lambda s:time.monotonic()>=deadline,sec+5)
    try:
        until(lambda s:s['ready'] and s['voice']=='ready',160)
        stream=client.open(origin+'/api/stream',timeout=5)
        def readstream():
            for line in stream:
                if line.startswith(b'data:'):
                    poses=json.loads(line[5:])
                    assert len(poses)==3
                    return time.monotonic(),poses
            raise RuntimeError('lost connection')
        t0,_=readstream()
        status['op']='idle'
        samples=[]
        for _ in range(60):
            if len(samples)%10==0:api('state')
            samples.append(readstream()[0])
        hz=59/(samples[-1]-samples[0])
        print('SSE Hz',round(hz,3))
        assert hz>8 and hz<12
        stream.close()
        assert not api('cmd',dict(action='text',text='不要推'))['ok']
        for text in ('全队紧急救援','全体集结到路口','无人机低空巡逻 A 区'):
            post('text',text=text)
            proposal=api('state')['proposal']
            post('approve',id=proposal['id'],confirm=False)
        status['op']='armstop'
        post('inject',kind='block',x=0.,y=-10.)
        until(lambda s:target(s,'H12'),10)
        span(1)
        post('text',text='一号车把 H12 推开')
        proposal=api('state')['proposal']
        post('approve',id=proposal['id'],confirm=False)
        post('clear',target='H12',device='g1',x=0.,y=-7.6)
        until(lambda s:.16 < (dev(s,'g1').get('arm_travel') or 0) < .85,35)
        t0=time.perf_counter()
        post('estop')
        ack=round((time.perf_counter()-t0)*1000,1)
        frozen=until(lambda s:s['estop'] and s['can_reset'],6)
        saved=dev(frozen,'g1')['arm_travel']
        again=span(1.5)
        print('STOP ack ms',ack,'arm locked',saved,dev(again,'g1')['arm_travel'])
        assert abs(saved-dev(again,'g1')['arm_travel'])<=.005 and 0<saved<1
        assert abs(again['blocks']['H12'][1]+10)<.01
        post('reset',confirm=True)
        until(lambda s:not s['estop'])
        status['op']='clear'
        post('clear',target='H12',device='g1',x=0.,y=-7.6)
        cleared=until(lambda s:target(s,'H12').get('cleared'),55)
        laser=target(cleared,'H12')['laser_check']
        print('LASER',laser,cleared['blocks'])
        assert math.dist(cleared['blocks']['H12'],(0,-7.6))<.01
        assert laser['edge_hits'] and laser['free'] and not laser['stale']
        span(2)
        status['op']='muster'
        post('muster',x=0.,y=-12.)
        until(lambda s:all(d['state']=='待命' for d in s['devices']) and dev(s,'uav')['z']>9,30)
        span(1)
        status['op']='patrol'
        post('patrol',x0=-9.,x1=-5.,y0=-14.,y1=-4.)
        until(lambda s:target(s,'V03').get('still'),32)
        span(1)
        status['op']='rally'
        assert all(dev(api('state'),k)['state']=='待命' for k in ['g1','g2'])
        post('rally',x0=-12.,y0=-14.,x1=12.,y1=-4.)
        if api('state').get('proposal'):raise RuntimeError('rally still pending')
        until(lambda s:dev(s,'uav')['state']=='低空巡逻',5)
        span(14)
        post('estop')
        until(lambda s:s['can_reset'])
        post('reset',confirm=True)
        until(lambda s:not s['estop'])
        status['op']='fire'
        post('goto',device='uav',x=-17.5,y=16.9)
        until(lambda s:target(s,'F01'),45)
        final=span(3)
        assert all(dev(final,k)['state']=='待命' for k in ['g1','g2'])
        assert final['map']['height_obs']>0 and len(final['map']['height'])<60000
        print('HEIGHT',final['map']['height_obs'],final['map']['height_frames'])
        assert next(f for f in final['scene']['fires'] if f['id']=='F01')['detected']
        print('STILL',target(final,'V03').get('still'))
        json.dump(dict(sse_hz=hz,estop_ack_ms=ack,frozen_arm=saved,later_arm=dev(again,'g1')['arm_travel'],
                       laser=laser,physics=cleared['blocks'],still=target(final,'V03').get('still'),
                       scene=final['scene'],height_obs=final['map']['height_obs'],height_bytes=len(final['map']['height'])),
                  (frames/'checks.json').open('w'),indent=2)
        post('report')
        print('EXERCISE COMPLETE')
    finally:
        c.done.set()
        worker.join(5)
        trace.close()
if __name__=='__main__':
    passed=[]
    def run(c,url):
        try:exercise(c,url);passed.append(True)
        except Exception:traceback.print_exc()
        finally:c.done.set()
    desk.main(test=True,open_panel=run)
    if not passed:raise SystemExit(1)
