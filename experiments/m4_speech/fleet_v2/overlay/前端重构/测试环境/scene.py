"""仅供前端测试。用项目自带网格渲染机载画面，代替 Gazebo 相机。不参与正式运行。"""
from math import cos, sin, tan, pi
from pathlib import Path
from xml.etree import ElementTree as ET
import sys
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FLEET = ROOT/'RescueBot-HRI/fleet'
ART = FLEET/'art/industrial_park'
sys.path[:0] = [str(FLEET), str(FLEET/'art')]
import park
from build_scenery import COLORS

NS = {'c': 'http://www.collada.org/2005/11/COLLADASchema'}
LIGHT = -np.array([.4, .55, -.8])/np.linalg.norm([.4, .55, -.8])


def mesh(name):
    scene = ET.parse(ART/f'meshes/{name}.dae')
    verts = np.array(scene.find('.//c:source[@id="pos"]/c:float_array', NS).text.split(), float).reshape(-1, 3)
    tris, cols, mats = [], [], []
    for node in scene.findall('.//c:triangles', NS):
        mat = node.attrib['material'][4:]
        if mat == 'ground':
            continue
        t = np.array(node.find('c:p', NS).text.split(), int).reshape(-1, 3, 2)[:, :, 0]
        rgb = COLORS.get(mat)
        if rgb is None:
            color=scene.find(f'.//c:effect[@id="fx-{mat}"]//c:diffuse/c:color', NS)
            rgb=''.join(f'{round(255*float(component)):02x}' for component in color.text.split()[:3])
        tris.append(verts[t])
        cols += [[int(rgb[i:i+2], 16) for i in (4, 2, 0)]]*len(t)   # BGR
        mats += [mat]*len(t)
    return np.concatenate(tris), np.array(cols, float), mats


def turn(tris, x, y, z, yaw):
    c, s = cos(yaw), sin(yaw)
    return tris@np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])+[x, y, z]


def lit(tris, cols):
    n = np.cross(tris[:, 1]-tris[:, 0], tris[:, 2]-tris[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    return np.clip(cols*(.62+.5*np.clip(n@LIGHT, 0, 1))[:, None], 0, 255), n


class Scene:
    def __init__(self):
        parts = [mesh(n)[:2] for n in ('perimeter', 'office', 'warehouse', 'salvage', 'pipeyard', 'steelwork')]
        self.static = np.concatenate([p[0] for p in parts])
        self.colors, self.normals = lit(self.static, np.concatenate([p[1] for p in parts]))
        self.models = {n: mesh(n)[:2] for n in ('uav', 'g1', 'g2', 'casualty1', 'casualty2', 'fire', 'hazard', 'block')}
        self.ground = cv2.imread(str(ART/'meshes/asphalt.png')) if str(ART).isascii() else None
        if self.ground is None:
            self.ground = cv2.imdecode(np.fromfile(ART/'meshes/asphalt.png', np.uint8), 1)
        self.tags, self.props, self.signs = {}, [], []

    def tag(self, n):
        if n not in self.tags:
            self.tags[n] = cv2.imdecode(np.fromfile(ART/f'materials/textures/park_tag{n}.png', np.uint8), 0)
        return self.tags[n]

    def shift(self, i, name, item):
        t, c = self.models[name]
        t = turn(t, item['x'], item['y'], 0, item['yaw'])
        self.props[i] = (t, *lit(t, c))

    def place(self, item, tag):
        kind = item['kind']
        name = {'victim': 'casualty1' if tag % 2 else 'casualty2', 'block': 'block', 'fire': 'fire'}.get(kind, 'hazard')
        t, c = self.models[name]
        t = turn(t, item['x'], item['y'], 0, item['yaw'])
        self.props.append((t, *lit(t, c)))
        if kind == 'block':
            return
        c, s = cos(item['yaw']), sin(item['yaw'])
        put = lambda a, b, z: (item['x']+a*c-b*s, item['y']+a*s+b*c, z)
        h, k = .425, .575
        self.signs.append((tag, np.array([put(0, -h, .73+h), put(0, h, .73+h), put(0, h, .73-h), put(0, -h, .73-h)]), (c, s, 0)))
        self.signs.append((tag, np.array([put(-k, k, 1.18), put(k, k, 1.18), put(k, -k, 1.18), put(-k, -k, 1.18)]), (0, 0, 1)))

    def view(self, dev, poses):
        air = dev == 'uav'
        w, h, fov = (480, 360, 1.38) if air else (400, 300, 1.35)
        f = w/2/tan(fov/2)
        x, y, z, yaw = poses[dev]
        c, s = cos(yaw), sin(yaw)
        right = np.array([s, -c, 0.])
        if air:
            eye, down, fwd = np.array([x, y, z-.16]), np.array([-c, -s, 0.]), np.array([0, 0, -1.])
        else:
            eye, down, fwd = np.array([x+.34*c, y+.34*s, .74]), np.array([0, 0, -1.]), np.array([c, s, 0.])
        R = np.stack([right, down, fwd])
        img = np.full((h, w, 3), (222, 199, 168), np.uint8)
        u, v = np.meshgrid(np.arange(w)-(w-1)/2, np.arange(h)-(h-1)/2)
        rays = (u[..., None]*right+v[..., None]*down)/f+fwd
        hit = rays[..., 2] < -1e-3
        dist = np.where(hit, -eye[2]/np.where(hit, rays[..., 2], -1), 0)
        gx, gy = eye[0]+rays[..., 0]*dist, eye[1]+rays[..., 1]*dist
        gh, gw = self.ground.shape[:2]
        floor = cv2.remap(self.ground, np.float32((gx+25)/50*gw), np.float32((20-gy)/40*gh),
                          cv2.INTER_AREA if air else cv2.INTER_LINEAR, borderValue=(112, 116, 103))
        img[hit] = np.clip(floor[hit]*1.12, 0, 255)
        sets = [(self.static, self.colors, self.normals), *self.props]
        for name in ('uav', 'g1', 'g2'):
            if name != dev:
                t, col = self.models[name]
                t = turn(t, poses[name][0], poses[name][1], poses[name][2] if name == 'uav' else 0, poses[name][3])
                sets.append((t, *lit(t, col)))
        jobs = []
        for tris, cols, normals in sets:
            keep = np.einsum('ij,ij->i', normals, tris[:, 0]-eye) < 0
            cam = (tris[keep]-eye)@R.T
            ok = (cam[:, :, 2].min(1) > .08) & (cam[:, :, 2].min(1) < 48)
            cam, col = cam[ok], cols[keep][ok]
            uv = cam[:, :, :2]/cam[:, :, 2:]*f+[(w-1)/2, (h-1)/2]
            seen = (uv[:, :, 0].max(1) > 0) & (uv[:, :, 0].min(1) < w) & (uv[:, :, 1].max(1) > 0) & (uv[:, :, 1].min(1) < h)
            for p, q, d in zip(np.int32(np.clip(uv[seen], -4000, 4000)*16), col[seen], cam[seen][:, :, 2].mean(1)):
                jobs.append((d, p, q))
        for tag, quad, normal in self.signs:
            if np.dot(quad.mean(0)-eye, normal) > 0:
                continue
            cam = (quad-eye)@R.T
            if cam[:, 2].min() < .1:
                continue
            uv = np.float32(cam[:, :2]/cam[:, 2:]*f+[(w-1)/2, (h-1)/2])
            if uv[:, 0].max() < 0 or uv[:, 0].min() > w or uv[:, 1].max() < 0 or uv[:, 1].min() > h:
                continue
            jobs.append((cam[:, 2].mean()-.25, tag, uv))
        jobs.sort(key=lambda j: -j[0])
        for d, a, b in jobs:
            if isinstance(a, int):
                M = cv2.getPerspectiveTransform(np.float32([[0, 0], [299, 0], [299, 299], [0, 299]]), b)
                small = cv2.warpPerspective(self.tag(a), M, (w, h), flags=cv2.INTER_AREA)
                mask = np.zeros((h, w), np.uint8)
                cv2.fillConvexPoly(mask, np.int32(b*16), 255, cv2.LINE_AA, 4)
                m = mask[..., None]/255.
                img = np.uint8(img*(1-m)+small[..., None]*m)
            else:
                haze = min(1, d/90)
                cv2.fillConvexPoly(img, a, tuple(b*(1-haze)+np.array([205, 190, 170])*haze), cv2.LINE_AA, 4)
        return img


if __name__ == '__main__':
    import time
    sc = Scene()
    for i, it in enumerate(park.sites()):
        it['kind'] = 'victim' if it['id'][0] == 'V' else 'hazard'
        sc.place(it, int(it['id'][1:])+(9 if it['id'][0] == 'H' else 0))
    P = dict(uav=(8, 6, 10, .4), g1=(-3.6, -9, 0, pi), g2=(8.4, 4.4, 0, 1.4))
    rows = []
    for n in P:
        t = time.time(); im = sc.view(n, P); print(n, round(time.time()-t, 3))
        rows.append(cv2.resize(im, (480, 360)))
    cv2.imencode('.jpg', np.hstack(rows))[1].tofile(sys.argv[1])
