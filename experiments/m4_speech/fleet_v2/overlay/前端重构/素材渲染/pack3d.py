"""把 bake.mjs 与 render.mjs ground 的结果并入 site.svg，供三维沙盘读取。python -X utf8 pack3d.py <raw 目录> <web 目录>
几何放在 <metadata> 里，不影响 SVG 显示，也不需要改后端的静态文件白名单。"""
import base64, io, json, re, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
raw, web = map(Path, sys.argv[1:3])
fleet = Path(__file__).resolve().parents[2]/'RescueBot-HRI/fleet'
m = json.loads((raw/'ground.json').read_text())
a = np.frombuffer((raw/'ground.raw').read_bytes(), np.uint8).reshape(m['H'], m['W'], 4)
light = Image.fromarray(a[..., 0]).filter(ImageFilter.GaussianBlur(2.2))
light = (np.asarray(light, np.float32)/255)[..., None]**2.2
tex = Image.open(fleet/'art/industrial_park/meshes/asphalt.png').convert('RGB').resize((m['W'], m['H']), Image.LANCZOS)
g = (np.asarray(tex, np.float32)/255)**2.2*1.42*np.clip(light, 0, 1.2)
lum = (g@[.2126, .7152, .0722])[..., None]
g = (lum+(g-lum)*.7)*[.95, .99, 1.05]
img = Image.fromarray(np.uint8(np.clip(g, 0, 1)**(1/2.2)*255)).resize((2048, 1638), Image.LANCZOS)
buf = io.BytesIO(); img.save(buf, 'WEBP', quality=76, method=6); img.save(raw/'ground.jpg')
info = json.loads((raw/'scene.json').read_text())
info['ground'] = 'data:image/webp;base64,'+base64.b64encode(buf.getvalue()).decode()
info['data'] = base64.b64encode((raw/'scene.bin').read_bytes()).decode()
svg = (web/'site.svg').read_text(encoding='utf-8')
svg = re.sub(r'<metadata id="scene">.*?</metadata>\n', '', svg, flags=re.S)
svg = svg.replace('</svg>', '<metadata id="scene">'+json.dumps(info, separators=(',', ':'))+'</metadata>\n</svg>')
(web/'site.svg').write_text(svg, encoding='utf-8', newline='\n')
print('地面', len(buf.getvalue())//1024, 'KB  几何', len(info['data'])//1024, 'KB  合计', (web/'site.svg').stat().st_size//1024, 'KB')
