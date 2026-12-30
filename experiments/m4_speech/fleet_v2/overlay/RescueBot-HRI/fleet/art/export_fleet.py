"""Rebuild the four COLLADAs from the same procedural meshes as the web console."""
from pathlib import Path
import json
import subprocess
import sys

import build_scenery as geo

def export(source, output):
    js = """
    import {ugv, arm, run, whole} from './models.mjs';
    import {studio} from './geometry.mjs';
    const base=(mat,n)=>[...ugv(mat,n), ...run(0), ...arm().base];
    const meshes={g1:base('race',1),g2:base('hazard',2),uav:whole('uav'),blade:arm().tip};
    console.log(JSON.stringify({studio, meshes}));
    """
    raw = subprocess.check_output(['node','--input-type=module','-e',js],cwd=source)
    data = json.loads(raw)
    geo.OUT = Path(output)
    geo.COLORS.update(data['studio'])
    for name, faces in data['meshes'].items():
        model=geo.Geometry()
        for f in faces:
            model.poly(f['mat'], f['p'])
        model.save(name)
        print(name,len(faces),'triangles')

if __name__=='__main__':
    source = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[3]/'前端重构/素材渲染'
    export(source, geo.OUT)
