from motion import pose
from choreography import effects, formation
from models import models, f
from check import validate
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np, ctypes, sys, wave, functools
from math import sin, cos, pi
counts = [validate(Path('build', name + '.obj')) for _, _, name in models]
assert counts == [398,370,366,401,360,350]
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
    (0,"01   /   KITE","脉冲小队","从长方体和矩形棱台开始。","两种形状共用一套网格生成逻辑。","SCULTA RATTLE   /   Rust 方言"),
    (3,"02   /   GRIP","一声响指","拇指与中指抵紧，","中指弹向掌心，唤醒全队。","14 个活动指段"),
    (4,"03   /   EMBER","折叠护手","两侧装甲成对展开。","每个零件都保持原有形状。","OBJ 零件   /   Python 动画"),
    (5,"04   /   SCARAB","六足交替步态","三足抬起，三足支撑。","两组轮流迈步。","交替三足步态"),
    (1,"05   /   BASTION","保留 rustc 工作流","两条构建路径共用几何测试。","原生 Rattle 编译尚未完成。","src/main.rt   /   Rust 方言"),
    (3,"06   /   GRIP","指节特写","从手背看五指展开。","每节手指绕自己的关节转动。","运动测试   /   零件保持刚性"),
    (2,"07   /   PULSE","2,245 个零件通过测试","逐件检查，全部闭合。","13,470 个四边形面朝向正确。","导出 OBJ 模型实测"),
    (0,"08   /   RATTLE","六机集结","Rattle 的调试构建目标是 Rust 的十倍速。","本项目尚未实测。","10 倍   /   工具链目标"),
]
if "--en" in sys.argv:
    from english import shots
size = 1350
Y, X = np.ogrid[-1:1:1350j, -1:1:1350j]
bg = np.uint8([9, 15, 26] + np.exp(-2.8 * (X * X + Y * Y))[:, :, None] * [24, 37, 55])
cards = []
for k, tag, title, l1, l2, foot in shots:
    a = ['#51efdd','#ffa44a','#c090ff','#54caff','#ff597e','#ffd24a'][k]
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
for frame in range(37, 600, 75) if '--preview' in sys.argv else range(600):
    i = frame // 75
    u = frame % 75 / 75
    k = shots[i][0]
    v, c, name = models[k]
    v = pose(v,k,i,.48+.52*u if i==5 else u)
    im = cards[i].copy()
    h = [.75*cos(pi*u),.48+.23*sin(2*pi*u),.58*cos(2*pi*u),-.54+.94*u,.59*cos(2*pi*u),1.07*cos(pi*u)][k]
    e = [.12,.36,.07,.18,.05,.5][k]+.09*sin(pi*u*2)
    zoom = [72,71,85,81,80,69][k]+4*sin(pi*u)
    center = [0,0,0]
    if i == 5:
        h, e, zoom = pi+.98*(1-u), .24, 124-24*u
        center = [0,-.45,1.28]
    if i == 1:
        h,e,zoom = -.47+.85*u,.16,101+16*sin(pi*u)
        center = [-.42,-.9,1.14]
    if i == 7:
        v,c = formation(models,u)
        name = "ALL SIX"
        h,e,zoom = 0,.10,79
    if k == 4:
        roll = .54*sin(2*pi*u)
        v = v @ np.array([[cos(roll),0,-sin(roll)],[0,1,0],[sin(roll),0,cos(roll)]])
    if k in (0,2) and i!=7:
        v = v+[0,0,.18*sin(2*pi*u)]
    p = (v-center) @ np.array([[cos(h), sin(h)*sin(e), -sin(h)*cos(e)],[-sin(h), cos(h)*sin(e), -cos(h)*cos(e)],[0,cos(e),sin(e)]])
    faces = p[:, f].reshape(-1, 4, 3)
    N = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    N /= np.linalg.norm(N, axis=1)[:, None]
    light = 0.49 + np.maximum(0, N @ [-0.48, 0.68, 0.55]) * 0.84 + np.maximum(0, N @ [0.88, 0.25, -0.1]) * 0.52
    spec = 95 * np.maximum(0, N @ [-0.22, 0.32, 0.92]) ** 28
    rgb = np.uint8(np.clip(c.repeat(6, 0) * light[:, None] + spec[:, None], 0, 255))
    rgb[c.repeat(6, 0)[:, 0] == 161] = [145, 255, 248]
    surface = np.ascontiguousarray(faces * [zoom * 1.5, -zoom * 1.5, zoom * 1.5] + 675)
    screen = bg.copy()
    accent = [(81,239,221),(255,164,74),(192,144,255),(84,202,255),(255,89,126),(255,210,74)][k]
    for j in range(26):
        x = (j*487-frame*29)%1600-230
        y = (j*193)%1310
        screen[y:y+2,max(0,x):max(0,x+142)] = np.array(accent)*.38
    draw(size, len(surface), surface.ctypes.data, rgb.ctypes.data, screen.ctypes.data)
    stage=Image.fromarray(screen).resize((900,900),Image.Resampling.BILINEAR)
    origin=(450,450)
    if i==1:
        point=(np.array([-.68,-1.97,.45])-center) @ np.array([[cos(h), sin(h)*sin(e)],[-sin(h), cos(h)*sin(e)],[0,cos(e)]])
        origin=(450+point[0]*zoom,450-point[1]*zoom)
    if i!=5:
        effects(stage,k,u,origin,accent,i==7)
    im.paste(stage,(956,118))
    d = ImageDraw.Draw(im)
    d.rectangle((956, 963, 1856, 1019), fill=(9, 15, 26))
    label(1160, 990, name.upper() + '    /    ' + str(len(v)) + ' PARTS', 30, accent, 2)
    d.line((86, 1041, 86 + 1768 * (frame + 1) / 600, 1041), accent, 4)
    if '--preview' in sys.argv:
        im.resize((640, 360)).save('build/p%d.png' % i)
    else:
        sys.stdout.buffer.write(im.tobytes())
