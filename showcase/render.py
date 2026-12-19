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
sr = 44100
out = np.zeros(36 * sr)
for j in range(72):
    start = j * sr // 2
    t = np.arange(min(sr * 2, len(out) - start)) / sr
    for note in [[50, 57, 64, 66], [45, 52, 59, 64], [47, 54, 61, 62], [43, 50, 57, 59]][j // 8 % 4] if j % 4 == 0 else [None if j % 2 == 0 else [74, 78, 81, 76, 73, 71, 69, 76][j // 2 % 8]]:
        if note:
            out[start:start + len(t)] += (0.07 if note < 69 else 0.038) * np.sin(2 * np.pi * 440 * 2 ** ((note - 69) / 12) * t) * np.exp(-t * 2.8) * (1 - np.exp(-t * 90))
out[-sr:] *= np.linspace(1, 0, sr)
with wave.open('build/music.wav', 'wb') as g:
    g.setparams((1, 2, sr, 0, 'NONE', ''))
    g.writeframes((out * 32767).astype('<i2').tobytes())
shots = [(0, '01   /   SCULTA RATTLE', '为什么迁到 Rattle？', '保留 Rust 建模逻辑，', '逐步引入契约与证明。', 'Rust  →  Rattle   /   v0.1.0'), (1, '02   /   PORT', '从长方体到装甲', '原版 make_box 生成长方体。', '改写后，改变顶面尺寸就能生成棱台。', 'box   +   frustum    /    外部脚本装配'), (1, '03   /   WORKFLOW', '参数直接变成 OBJ', '两种形状共用顶点和面生成逻辑。', '输入五个尺寸，导出一个棱台零件。', 'sculta-rattle frustum 40 30 16 10 20 > part.obj'), (2, '04   /   RUST DIALECT', '保留 Rust 工作流', '同一份几何源码，默认用 rustc 构建。', '原生 Rattle 入口沿用相同的测试。', 'src/main.rt     /     #![dialect(Rust)]'), (2, '05   /   MESH TEST', '1,130 个零件通过测试', '逐件检查闭合性和面朝向。', '三台机甲，共 6,780 个四边形面。', '实测   /   Python 检查装配脚本导出的 OBJ'), (0, '06   /   CONTRACTS', '从测试走向证明', 'Rattle 支持用契约描述预期结果。', '下一步，尝试证明每条边都有反向边。', '验证计划   /   原生编译与证明尚未完成'), (0, '07   /   BUILD SPEED', '调试构建目标 10×', '相对 Rust，Rattle 追求更快的编译。', '增量构建目标低于 100 毫秒。', 'Rattle 官方目标   /   本项目尚未实测'), (1, '08   /   NEXT TEST', '导出速度怎么比？', '固定硬件、尺寸和输出方式，', '分别计时编译和批量导出。', '待测   /   rustc 与原生 Rattle'), (2, '09   /   OPEN SOURCE', '从一次测试开始', '运行 make showcase-test，', '复查三台机甲的网格。', 'github.com/ShuaixinHuang/sculta-rattle')]
if "--en" in sys.argv:
    from english import shots
size = 1350
Y, X = np.ogrid[-1:1:1350j, -1:1:1350j]
bg = np.uint8([9, 15, 26] + np.exp(-2.8 * (X * X + Y * Y))[:, :, None] * [24, 37, 55])
cards = []
for k, tag, title, l1, l2, foot in shots:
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
for frame in range(50, 900, 100) if '--preview' in sys.argv else range(900):
    i = frame // 100
    u = frame % 100 / 100
    k = shots[i][0]
    v, c, name = models[k]
    v = pose(v, k, i, u)
    im = cards[i].copy()
    close = i in (0, 2, 5)
    h = -0.62 + 1.24 * u if close else 0.84 * cos(pi * u)
    if k == 2:
        h = -.72 + .28*u if i == 3 else .76 - .31*u
    if i == 4:
        h = .83 + .28*sin(pi*u)
    e = 0.12 + 0.09 * sin(pi * u)
    zoom = 154 + 12 * u if close else 74 + 2 * sin(pi * u)
    p = (v - [0, 0, 1.7 if close else 0]) @ np.array([[cos(h), sin(h) * sin(e), -sin(h) * cos(e)], [-sin(h), cos(h) * sin(e), -cos(h) * cos(e)], [0, cos(e), sin(e)]])
    faces = p[:, f].reshape(-1, 4, 3)
    N = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    N /= np.linalg.norm(N, axis=1)[:, None]
    light = 0.49 + np.maximum(0, N @ [-0.48, 0.68, 0.55]) * 0.84 + np.maximum(0, N @ [0.88, 0.25, -0.1]) * 0.52
    spec = 95 * np.maximum(0, N @ [-0.22, 0.32, 0.92]) ** 28
    rgb = np.uint8(np.clip(c.repeat(6, 0) * light[:, None] + spec[:, None], 0, 255))
    rgb[c.repeat(6, 0)[:, 0] == 161] = [145, 255, 248]
    surface = np.ascontiguousarray(faces * [zoom * 1.5, -zoom * 1.5, zoom * 1.5] + 675)
    screen = bg.copy()
    draw(size, len(surface), surface.ctypes.data, rgb.ctypes.data, screen.ctypes.data)
    im.paste(Image.fromarray(screen).resize((900, 900), Image.Resampling.BILINEAR), (956, 118))
    d = ImageDraw.Draw(im)
    d.rectangle((956, 963, 1856, 1019), fill=(9, 15, 26))
    label(1160, 990, name.upper() + '    /    ' + str(len(v)) + ' PARTS', 30, a, 2)
    d.line((86, 1041, 86 + 1768 * (frame + 1) / 900, 1041), a, 4)
    if '--preview' in sys.argv:
        im.resize((640, 360)).save('build/p%d.png' % i)
    else:
        sys.stdout.buffer.write(im.tobytes())
