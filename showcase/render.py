from motion import pose
from models import models, f
from check import validate
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np, ctypes, sys, wave, functools
from math import sin, cos, pi
counts = [validate(Path('build', name + '.obj')) for _, _, name in models]
assert counts == [394, 370, 366]
draw = ctypes.CDLL('./build/depth.so').draw
draw.argtypes = [ctypes.c_int] * 2 + [ctypes.c_void_p] * 3
draw.restype = None
a = '#82f6ce'
w = '#eff6ff'
m = '#a3b7d0'

@functools.lru_cache(None)
def font(s, k):
    return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf' if k == 2 else '/usr/share/fonts/opentype/noto/NotoSansCJK-' + ('Bold' if k else 'Regular') + '.ttc', s, index=0 if k == 2 else 2)

def label(x, y, t, s, c=w, k=0):
    while font(s, k).getlength(t) > 835:
        s -= 1
    d.text((x, y), t, c, font(s, k), anchor='lm')
from score import music
music()
shots = [
    (0,"01 / KITE","展翼起飞","两种几何体，三台机甲。","共用一套网格生成逻辑。","SCULTA RATTLE / Rust 方言"),
    (1,"02 / BASTION","从长方体到装甲","缩小顶面，生成棱台。","两种形状都能导出 OBJ。","Python 脚本装配"),
    (2,"03 / PULSE","1,130 个零件通过测试","逐件检查，全部闭合。","6,780 个四边形面朝向正确。","导出模型实测"),
    (1,"04 / MIGRATION","保留 rustc 工作流","同一份几何源码。","两条构建路径共用测试。","原生 Rattle 编译尚未完成"),
    (0,"05 / RATTLE","构建能快十倍吗？","这是 Rattle 相对 Rust 的调试构建目标。","本项目尚未实测。","增量构建目标低于 100 毫秒"),
    (2,"06 / CONTRACTS","从测试走向证明","下一步尝试用 Rattle 契约","证明每条边都有反向边。","github.com/ShuaixinHuang/sculta-rattle"),
]
if "--en" in sys.argv:
    from english import shots
size = 1350
Y, X = np.ogrid[-1:1:1350j, -1:1:1350j]
bg = np.uint8([9, 15, 26] + np.exp(-2.8 * (X * X + Y * Y))[:, :, None] * [24, 37, 55])
cards = []
for k, tag, title, l1, l2, foot in shots:
    a = ['#51efdd','#ffa44a','#c090ff'][k]
    im = Image.new('RGB', (1920, 1080), (9, 15, 26))
    d = ImageDraw.Draw(im)
    label(86, 91, 'SCULTA   /   RATTLE', 34, w, 2)
    label(1450, 91, 'GEOMETRY    0.1.0', 32, m, 2)
    label(86, 307, tag, 32, a, 2)
    label(80, 435, title, 76, w, 1)
    label(86, 574, l1, 41)
    label(86, 650, l2, 41, m)
    label(86, 799, foot, 29, a, 2 if foot.isascii() else 0)
    label(86, 978, 'SHUAIXINHUANG    /    SCULTA-RATTLE', 26, m, 2)
    cards.append(im)
for frame in range(37, 450, 75) if '--preview' in sys.argv else range(450):
    i = frame // 75
    u = frame % 75 / 75
    k = shots[i][0]
    v, c, name = models[k]
    v = pose(v, k, i, u)
    im = cards[i].copy()
    close = i >= 3
    h = [.75*cos(pi*u), .48+.23*sin(2*pi*u), .58*cos(2*pi*u)][k]
    if close:
        h = [-.65+1.42*u,-.9+.42*u,-.95+1.35*u][k]
    e = [.12,.36,.07][k] + .09*sin(pi*u*2)
    zoom = ([126,108,115] if close else [72,71,85])[k] + 4*sin(pi*u)
    if k == 0:
        v = v + [0,0,.25*sin(2*pi*u)]
    if k == 2:
        v = v + [0,0,.17*sin(4*pi*u)]
    p = (v - [0, 0, [1.6,.6,0][k] if close else 0]) @ np.array([[cos(h), sin(h) * sin(e), -sin(h) * cos(e)], [-sin(h), cos(h) * sin(e), -cos(h) * cos(e)], [0, cos(e), sin(e)]])
    faces = p[:, f].reshape(-1, 4, 3)
    N = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    N /= np.linalg.norm(N, axis=1)[:, None]
    light = 0.49 + np.maximum(0, N @ [-0.48, 0.68, 0.55]) * 0.84 + np.maximum(0, N @ [0.88, 0.25, -0.1]) * 0.52
    spec = 95 * np.maximum(0, N @ [-0.22, 0.32, 0.92]) ** 28
    rgb = np.uint8(np.clip(c.repeat(6, 0) * light[:, None] + spec[:, None], 0, 255))
    rgb[c.repeat(6, 0)[:, 0] == 161] = [145, 255, 248]
    surface = np.ascontiguousarray(faces * [zoom * 1.5, -zoom * 1.5, zoom * 1.5] + 675)
    screen = bg.copy()
    accent = [(81,239,221),(255,164,74),(192,144,255)][k]
    for j in range(26):
        x = (j*487-frame*29)%1600-230
        y = (j*193)%1310
        screen[y:y+2,max(0,x):max(0,x+142)] = np.array(accent)*.38
    draw(size, len(surface), surface.ctypes.data, rgb.ctypes.data, screen.ctypes.data)
    im.paste(Image.fromarray(screen).resize((900, 900), Image.Resampling.BILINEAR), (956, 118))
    d = ImageDraw.Draw(im)
    d.rectangle((956, 963, 1856, 1019), fill=(9, 15, 26))
    label(1160, 990, name.upper() + '    /    ' + str(len(v)) + ' PARTS', 30, accent, 2)
    d.line((86, 1041, 86 + 1768 * (frame + 1) / 450, 1041), accent, 4)
    if '--preview' in sys.argv:
        im.resize((640, 360)).save('build/p%d.png' % i)
    else:
        sys.stdout.buffer.write(im.tobytes())
