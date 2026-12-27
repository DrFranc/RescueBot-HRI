"""Keep the web panel, ROS adapter, robot models and mission code paired."""
from pathlib import Path
import sys
import win32api
import win32event
import winerror

WEB = ('index.html','app.js','map.js','style.css','site.svg','uav.png','g1.png','g2.png')
BACK = ('mission.py','control.py','orders.py','park.py','desk.py','language.py','ros_link.py','vision.py')
MESH = tuple('art/industrial_park/meshes/'+k+'.dae' for k in ('g1','g2','uav'))
PICKS = ('original','round1','new')


def versions(root):
    store=root/'后端联调'
    new=store/'联调版'
    previous=store/'更新前/RescueBot-HRI/fleet'
    claude=root/'前端重构'
    result={}
    for pick in PICKS:
        web=new/'web' if pick=='new' else claude/('web-'+pick)
        data={'web/'+name:(web/name).read_bytes() for name in WEB}
        for name in BACK+MESH:
            src=new/name
            if pick!='new':
                src=previous/name
                if pick=='original' and name in ('mission.py','control.py','park.py'):
                    src=claude/'backend-original'/name
            data[name]=src.read_bytes()
        # strftime may reject non-ASCII literals on some Windows locales.
        if pick!='new':
            data['desk.py']=data['desk.py'].replace(
                'datetime.now().strftime("联合搜救-%Y%m%d-%H%M%S-%f")'.encode(),
                '("联合搜救-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))'.encode())
        for name in BACK:
            compile(data[name],name,'exec')
        result[pick]=data
    return result


def apply(fleet, versions, pick):
    current={name:(fleet/name).read_bytes() for name in versions[pick]}
    for name,old in current.items():
        if old not in [v[name] for v in versions.values()]:
            raise RuntimeError('存在未归档改动，已保留当前版本，请先备份并核对 '+name)
    changed=[]
    try:
        for name,b in versions[pick].items():
            if current[name]==b:continue
            changed.append(name)
            dest=fleet/name
            dest.write_bytes(b)
            if dest.read_bytes()!=b:raise IOError('Verify failed: '+name)
    except Exception:
        for name in changed:
            (fleet/name).write_bytes(current[name])
        raise
    print('Verified',pick,len(current),'files, updated',len(changed))


if __name__=='__main__':
    guard=win32event.CreateMutex(None,False,r'Local\RescueBot-HRI-M4-Live')
    if win32api.GetLastError()==winerror.ERROR_ALREADY_EXISTS:
        raise SystemExit('请先关闭正在运行的仿真。')
    root=Path(__file__).resolve().parents[1]
    pick=sys.argv[1].lower()
    if pick not in PICKS:raise SystemExit('No such version')
    apply(root/'RescueBot-HRI/fleet',versions(root),pick)
