"""把 render.mjs 的结果压成前端素材。python -X utf8 pack.py <raw 目录> <web 目录>
正射影像以 WebP 内嵌进 site.svg，沿用原有文件名，后端静态文件白名单不用改。"""
import base64, io, json, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
raw, web = map(Path, sys.argv[1:3])
fleet = Path(__file__).resolve().parents[2]/'RescueBot-HRI/fleet'


def read(name):
    m = json.loads((raw/f'{name}.json').read_text())
    return np.frombuffer((raw/f'{name}.raw').read_bytes(), np.uint8).reshape(m['H'], m['W'], 4)


for name in ('uav', 'g1', 'g2'):
    im = Image.fromarray(read(name), 'RGBA').resize((640, round(640*read(name).shape[0]/read(name).shape[1])), Image.LANCZOS)
    im.quantize(255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG).save(web/f'{name}.png', optimize=True)

if 'units' in sys.argv:   # 只更新设备图
    sys.exit()

a = read('ortho').astype(np.float32)
H, W = a.shape[:2]
ground = Image.open(fleet/'art/industrial_park/meshes/asphalt.png').convert('RGB').resize((W, H), Image.LANCZOS)
g = (np.asarray(ground, np.float32)/255)**2.2
top = np.clip((a[..., 3:]/255-.5)*2, 0, 1)
px = (a[..., :3]/255)**2.2
shade = np.where(top < 1, (px-top*0)/1, 0)
light = np.asarray(Image.fromarray(a[..., 0].astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)), np.float32)[..., None]/255
rgb = np.where(top > .02, px, g*1.42*np.clip(light**2.2, 0, 1.2))
# 冷灰阶调色。压低饱和度，让机器人和目标的颜色在图上始终最显眼。
lum = (rgb@[.2126, .7152, .0722])[..., None]
rgb = lum+(rgb-lum)*.62
rgb = rgb*[.93, .99, 1.07]
out = np.clip(rgb, 0, 1)**(1/2.2)
out = np.uint8(np.clip(out*255, 0, 255))
img = Image.fromarray(out).filter(ImageFilter.UnsharpMask(1.2, 60, 2))
buf = io.BytesIO(); img.save(buf, 'WEBP', quality=80, method=6)
img.resize((1250, 1000)).save(raw/'ortho.jpg', quality=88)
data = base64.b64encode(buf.getvalue()).decode()
(web/'site.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n'
    '<!-- 工业园正射影像，由 fleet/art 的仿真网格离线渲染。上北，每米 50 像素，不含任何人员与险情。 -->\n'
    f'<image width="{W}" height="{H}" href="data:image/webp;base64,{data}"/>\n</svg>\n', encoding='utf-8')
print(len(data)//1024, 'KB', [(p.name, p.stat().st_size//1024) for p in web.iterdir()])
sheet = Image.new('RGB', (1500, 480), '#1b2127')
for i, n in enumerate(('uav', 'g1', 'g2')):
    im = Image.open(web/f'{n}.png').convert('RGBA'); im.thumbnail((480, 460)); sheet.paste(im, (i*500+10, (480-im.height)//2), im)
sheet.save(raw/'units.png')
