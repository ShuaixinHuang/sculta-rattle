# SPDX-License-Identifier: GPL-3.0-or-later
"""Meridian 01. All part geometry comes from the specified Sculta or derived CLI.
This file describes parameter sets, transforms, materials and mechanical layout."""
import math
from math import pi, cos, sin, sqrt, atan2, degrees, radians, hypot
import numpy as np
I=np.eye(3)
def R(a):
    c,s=cos(a),sin(a)
    return np.array([[c,-s,0],[s,c,0],[0,0,1.]])
def X(a):
    c,s=cos(a),sin(a)
    return np.array([[1.,0,0],[0,c,-s],[0,s,c]])
def Y(a):
    c,s=cos(a),sin(a)
    return np.array([[c,0,s],[0,1.,0],[-s,0,c]])
def polar(r,a,z):
    return (r*cos(a),r*sin(a),z)
def offset(c,d):
    return tuple(float(a+b) for a,b in zip(c,d))
def fmt(a):
    if isinstance(a,str):return a
    if int(a)==a:return str(int(a))
    return format(a,'.14g')
# Display colour in sRGB, metallic fraction, roughness. Keys identify PBR finishes.
METALS={
 'satin':('bac2c9',.87,.285),'steel':('c6cfd5',.95,.145),
 'palladium':('d6dae0',.91,.235),'blacksteel':('303845',.85,.26),
 'slate':('434f62',.81,.32),'ash':('788697',.87,.29),
 'rose':('eca072',.93,.165),'brass':('e2ad53',.83,.22),
 'gold':('ffca80',.94,.175),'bronze':('ac642f',.87,.34),
 'midnight':('0a1e34',.59,.28),'enamel':('081b31',.37,.17),
 'blue':('103767',.68,.27),'cobalt':('135092',.86,.19),
 'lume':('efeccf',.085,.33),'porcelain':('f4efe1',.15,.28),
 'seal':('111728',.19,.47),'ruby':('b50e3c',.34,.145),
 'sapphire':('155b84',.55,.12),
 'blued':('182a5d',.85,.175),'vermilion':('e94c29',.37,.18),
 'glass':('c9eaff',.025,.072),'slot':('080c13',.43,.43),
 'graphite':('222936',.8,.31)
}
class Spec:
    def __init__(self,lod):
        self.lod=lod
        self.f={'fit':.135,'travel':.32,'high':1.,'stress':1.75}[lod]
        self.ops=[];self.bykey={};self.nodes=[];self.parts={};self.pivots={}
        self.parents={};self.drives=[];self.pins=[]
        self.category='00'
    def quality(self,n,step=4,least=12,maxn=4096):
        return min(maxn,max(least,step*math.ceil(n*self.f/step)))
    def smooth(self,n):return min(36,max(1,round(n*self.f)))
    def define(self,*args,flat=False):
        args=list(map(fmt,args))
        tool='profiles' if args[0] in ('turn','gear','rose','beam','arc','ring') else 'sculta'
        key=(tool,tuple(args))
        if key not in self.bykey:
            self.bykey[key]=len(self.ops)
            self.ops.append({'tool':tool,'args':args,'flat':flat,'label':''})
        return self.bykey[key]
    def group(self,path,xyz=(0,0,0),axis=I,parent=None):
        assert path not in self.parents
        self.parents[path]={'T':list(map(float,xyz)),'R':axis.tolist(),'parent':parent}
        self.category=path
    def add(self,part,mat,xyz=(0,0,0),axis=I,label=None,group=None):
        assert mat in METALS
        assert np.linalg.det(axis)>0
        if label is None:label=self.ops[part]['args'][0]
        if not self.ops[part]['label']:self.ops[part]['label']=label
        self.nodes.append([group or self.category,part,mat,list(map(float,xyz)),axis.tolist(),label])
    def cyl(self,r,h,n=192):
        return self.define('cyl',r,h,self.quality(n))
    def pipe(self,r,i,h,n=240):
        return self.define('pipe',r,i,h,self.quality(n))
    def glass(self,r,h,n):
        return self.rev([(r-.08,-.5*h),(r,-.5*h+.08),(r,.25*h),
                         (.94*r,.29*h),(.713*r,.395*h),(.41*r,.47*h),(.17*r,.5*h)],n)
    def rev(self,profile,n=320):
        return self.define('revolve',self.quality(n),*(q for v in profile for q in v))
    def tor(self,r,d,n=288,m=28):
        return self.define('torus',r,d,self.quality(n),self.quality(m,4,8))
    def ball(self,r,n=96,m=40):
        return self.define('sphere',r,self.quality(n),self.quality(m,4,8))
    def lathe(self,pts,n=360):
        return self.define('ring',self.quality(n),*(q for v in pts for q in v))
    def turning(self,r,i,h,e,n=256,q=4,knurl=0,depth=0):
        count=self.quality(n)
        if knurl:count=knurl*max(5,round(n/knurl*self.f))
        return self.define('turn',count,self.smooth(q),r,i,h,e,knurl,depth)
    def arc(self,r,a,b,w,h,e,n=204,q=4,r2=None):
        return self.define('arc',self.quality(n,4,12,32768),self.smooth(q),e,r,r if r2 is None else r2,a,b-a,w,h)
    def beam(self,pts,w,h,e,n=48,q=4):
        def norm(a):return [a,a,a] if np.isscalar(a) else list(a)
        return self.define('beam',max(1,round(n*self.f)),self.smooth(q),e,
                           *(a for p in pts for a in p),*norm(w),*norm(h))
    def billet(self,w,l,h,e,q=4):
        return self.beam([(0,-l/2,0),(0,-l/6,0),(0,l/6,0),(0,l/2,0)],w,h,e,1,q)
    def rose(self,r,i,h,a,n,m,p,k):
        return self.define('rose',self.quality(n,4,4*p,16384),self.quality(m,4,int(4*k),1024),r,i,h,a,p,k)
    def prism(self,h,points):
        return self.define('extrude',h,*(a for xy in points for a in xy),flat=True)
    def gear(self,t,m,inner,height=.28,q=10):
        return self.define('gear',t,max(3,self.smooth(q)),m,inner,height,min(m*.108,.022))
    def pin(self,x,y,z,r=.48,ang=.43,face='blued',axis=I):
        # Head includes the turned shoulder and chamfer. Slit is a dark insert.
        self.add(self.cyl(r*1.13,.065,100),'blacksteel',(x,y,z-.018),axis,'screw socket')
        self.add(self.rev([(r*.89,-.017),(r,.017),(r,.082),(r*.92,.115),(r*.77,.127)],128),
                 face,(x,y,z),axis,'slotted screw')
        self.add(self.billet(r*.235,r*1.47,.017,.005,3),'slot',offset((x,y,z),axis@np.array([0,0,.132])),axis@R(ang),'screw slit')
    def stone(self,x,y,z,r=.6):
        self.add(self.turning(1.37*r,.89*r,.115,.024,120,3),'gold',(x,y,z),I,'chaton')
        self.add(self.rev([(r*.89,-.06),(r,.032),(.84*r,.101),(.61*r,.124)],96),'ruby',(x,y,z),I,'synthetic ruby')
        self.add(self.cyl(.28*r,.032,80),'palladium',(x,y,z+.138),I,'pivot endstone')
    def stroke(self,a,b,w,h,z,mat,name,e=.025):
        x,y=a;u,v=b
        self.add(self.billet(w,hypot(v-y,u-x),h,min(e,w*.42,h*.42),3),mat,
                 ((x+u)*.5,(y+v)*.5,z),R(atan2(v-y,u-x)-pi/2),name)
    def ring(self,r,i,h,e,z,mat,name,n=528,q=5,knurl=0,depth=0):
        self.add(self.turning(r,i,h,e,n,q,knurl,depth),mat,(0,0,z),I,name)

def case(s):
    s.group('01 Case')
    s.ring(20.63,17.88,5.45,.52,-.31,'satin','brushed middle',1080,9)
    s.ring(20.90,20.47,1.26,.092,-.31,'blacksteel','case waist',1024,4)
    s.ring(20.98,20.67,.16,.048,-.917,'rose','case lower lip',1024,4)
    s.ring(20.98,20.67,.16,.048,.29,'rose','case upper lip',1024,4)
    s.ring(20.81,18.05,.62,.135,2.52,'steel','bezel seat',1024,6)
    s.ring(20.89,18.47,.59,.081,3.016,'rose','coin edge',1680,5,144,.135)
    # Sloping top bezel. Horizontal and chamfer surfaces have independent normals.
    crown=[(20.50,-.46),(20.96,-.21),(21.,-.02),(20.97,.16),(20.73,.29),
           (19.28,.69),(19.04,.70),(18.61,.56),(18.45,.40),(18.45,-.46)]
    s.add(s.lathe(crown,1536),'palladium',(0,0,3.70),I,'mirror polished bezel')
    s.add(s.tor(20.568,.043,1048,16),'steel',(0,0,4.033),I,'bezel bright bevel')
    s.add(s.tor(19.56,.036,1016,16),'rose',(0,0,4.317),I,'bezel rose border')
    s.ring(18.73,18.31,.32,.075,4.01,'rose','crystal retaining lip',1152,6)
    s.ring(18.38,18.12,.30,.032,3.77,'seal','front gasket',1024,4)
    s.add(s.lathe([(18.48,-1.22),(18.63,-.97),(18.36,.92),(18.18,.95),
                   (17.55,-.68),(17.55,-1.22)],960),'blacksteel',(0,0,2.61),I,'sloping rehaut')
    s.ring(18.05,17.90,.16,.032,2.76,'gold','rehaut fine line',1024,4)
    s.ring(20.43,16.66,1.35,.20,-3.525,'steel','exhibition back',888,5)
    s.ring(19.98,16.56,.36,.076,-4.291,'satin','caseback flange',1024,6)
    s.ring(16.82,16.47,.34,.062,-4.42,'rose','rear retaining lip',840,4)
    for i in range(8):
        a=pi/8+i*pi/4; p=polar(18.41,a,-4.46)
        s.add(s.cyl(.682,.07,128),'graphite',p,X(pi),'rear countersink')
        s.add(s.cyl(.536,.08,128),'steel',polar(18.41,a,-4.485),X(pi),'case back screw')
        s.add(s.billet(.112,.82,.017,.006,2),'slot',polar(18.41,a,-4.53),R(a+.54),'case back slot')
    s.group('02 Sapphire')
    s.add(s.glass(18.315,.50,960),'glass',(0,0,3.888),I,'front domed sapphire')
    s.add(s.cyl(16.69,.33,768),'glass',(0,0,-4.18),I,'display back sapphire')
    s.group('03 Lugs')
    for flip in (0,pi):
        turn=R(flip)
        for side in (-1,1):
            pts=[(side*10.03,15.75,-.18),(side*11.8,18.42,-.29),
                 (side*11.68,21.37,-.83),(side*11.45,23.97,-2.12)]
            s.add(s.beam(pts,[4.1,3.46,2.32],[4.72,4.00,2.44],.46,96,9),'satin',(0,0,0),turn,'curved lug')
            pts2=[(side*10.3,16.45,1.64),(side*11.92,18.7,1.90),
                  (side*12.22,21.46,.95),(side*11.86,24.21,-1.166)]
            s.add(s.beam(pts2,[1.27,1.04,.62],[.99,.48,.39],.162,80,6),'steel',(0,0,0),turn,'lug chamfer')
            normal=turn@Y(side*pi/2)
            p=tuple(turn@np.array([side*12.645,22.85,-1.58]))
            s.add(s.cyl(.60,.154,96),'steel',p,normal,'lug cap')
            s.add(s.cyl(.275,.159,84),'blacksteel',p,normal,'spring bar recess')
        s.add(s.cyl(.56,24.53,144),'ash',tuple(turn@np.array([0,22.85,-1.58])),turn@Y(pi*.5),'spring bar')
    s.group('04 Winding crown')
    axis=Y(pi/2)
    def c(part,mat,x,name):
        s.add(part,mat,(x,0,-.43),axis,name)
    c(s.cyl(.54,9.1,128),'steel',17.90,'stem')
    c(s.rev([(1.94,-1.),(2.18,-.75),(2.07,-.16),(1.70,.32),(1.67,.77)],352),'steel',21.18,'winding tube')
    c(s.turning(2.96,1.42,1.74,.22,936,6,52,.23),'rose',22.73,'fluted crown rim')
    c(s.cyl(1.51,1.78,240),'satin',22.76,'crown core')
    c(s.turning(2.74,.82,.35,.108,360,6),'steel',23.68,'crown face')
    c(s.ball(1.49,144,64),'sapphire',22.776,'cabochon')
    c(s.tor(1.13,.09,240,28),'rose',23.78,'gem rim')
    for side in (-1,1):
        pts=[(18.97,side*3.60,-.33),(20.77,side*3.94,-.34),(21.6,side*3.95,-.42),(22.32,side*3.53,-.45)]
        s.add(s.beam(pts,[2.1,1.19,.51],[3.68,3.22,1.93],.23,68,5),'steel',label='crown shoulder')

def movement(s):
    s.group('10 Calibre base')
    s.ring(17.91,16.19,4.20,.18,-.82,'ash','movement spacer',720,5)
    s.add(s.cyl(16.50,.39,640),'slate',(0,0,-2.161),I,'main plate')
    s.add(s.rose(16.55,1.72,.198,.031,1112,110,82,13),'graphite',(0,0,-1.93),I,'engine turned base')
    s.add(s.cyl(1.75,.23,256),'graphite',(0,0,-1.95),I,'central bearing seat')
    s.ring(16.50,15.97,.41,.06,-1.69,'rose','calibre rim',576,5)
    for k in range(12):
        a=pi*k/6
        s.pin(*polar(15.26,a,-1.797),.45,a)
    # Axial heights stagger each meshing pair. All dimensions use mm.
    # Each tuple gives teeth on the driver, teeth on the driven pinion,
    # module, direction from driver to pinion and centre-plane elevation.
    pairs=[(72,12,.180,-28.,-1.290),(72,12,.125,26.,.179),
           (80,8,.110,-60.,-.437),(60,10,.095,-124.,.565)]
    centers=[polar(7.56,radians(152),0)[:2]]
    for teeth,pinion,mod,theta,z in pairs:
        d=(teeth+pinion)*mod/2
        b=offset(centers[-1],polar(d,radians(theta),0))
        centers.append(tuple(0 if abs(v)<1e-9 else v for v in b))
    assert centers[1]==(0,0)
    def wheel(parent,x,y,z,t,mod,phi,rim,h,material,arms,hub,twist=.20):
        radius=t*mod*.5
        inner=radius-1.14*mod-rim
        assert inner>hub+.06
        s.group(parent,(x,y,z),R(phi))
        s.add(s.gear(t,mod,inner,h,11),material,label=str(t)+' tooth wheel')
        s.add(s.turning(inner+.04,inner-.10,h+.062,.028,240,4),'gold',label='burnished edge')
        s.add(s.cyl(hub,h+.078,180),material,label='wheel hub')
        s.add(s.tor(hub*.76,.035,132,16),'gold',(0,0,h/2+.052),I,'hub beading')
        w=min(hub*.59,rim*.83)
        for j in range(arms):
            a=2*pi*j/arms+.19
            r0=max(.14,hub*.77)
            tpts=[(r0,0,0),((inner+r0)*.46,-twist,0),
                  (inner*.78,twist*.23,0),polar(inner+.04,twist/inner,0)]
            s.add(s.beam(tpts,[w*1.51,w*.613,w*1.17],h*.91,min(.035,w*.24),28,4),material,(0,0,0),R(a),'swept spoke')
        s.pivots[parent]=[x,y,z]
    def pivot(i,x,y,height,r):
        s.group('11 Arbor %02d'%i)
        s.add(s.cyl(r,height+1.92,144),'steel',(x,y,(height-1.92)*.5),I,'arbor')
        s.add(s.turning(r*2.03,r*1.012,.19,.033,124,3),'rose',(x,y,-1.72),I,'lower bushing')
        s.add(s.cyl(r*1.66,.12,112),'palladium',(x,y,height-.076),I,'upper shoulder')
    parts=['12 Barrel','13 Centre','14 Third','15 Fourth','16 Escape']
    saddle=[1.138,1.20,1.09,1.04,.404]
    post=[.57,.374,.267,.184,.155]
    for i,(x,y) in enumerate(centers):
        pivot(i,x,y,saddle[i],post[i])
        if i==4:
            wheel(parts[i],x,y,-.131,15,.241,-.17,.182,.21,'rose',5,.323,.17)
            continue
        t,p,mod,theta,z=pairs[i]
        a=radians(theta)
        target=centers[i+1]
        d=hypot(target[0]-x,target[1]-y)
        assert abs(d-(t+p)*mod*.5)<1e-8
        s.drives.append(dict(driver=parts[i],driven=parts[i+1],teeth=t,pinion=p,
                             module_mm=mod,meshing_z_mm=z,distance_mm=d,ratio=t/p))
        if i==0:
            s.group(parts[i],(x,y,z),R(a))
            s.add(s.gear(t,mod,5.74,.364,12),'brass',label='barrel toothing')
            s.add(s.turning(5.793,5.36,1.314,.079,478,5),'bronze',(0,0,.197),I,'spring barrel')
            s.add(s.cyl(5.41,.085,384),'slate',(0,0,-.493),I,'barrel base')
            s.add(s.arc(.809,-.81,pi*18.55,.164,.53,.022,2304,3,5.21),'palladium',(0,0,.55),I,'coiled mainspring')
            s.add(s.cyl(.83,1.33,176),'bronze',(0,0,.231),I,'mainspring collet')
            s.add(s.turning(5.68,5.24,.28,.084,520,5),'gold',(0,0,1.024),I,'barrel rim')
            s.add(s.turning(1.447,.71,.25,.054,240,4),'brass',(0,0,1.022),I,'barrel cap')
            for j in range(6):
                s.add(s.billet(.316,4.10,.227,.067,5),'brass',(3.32*cos(pi*j/3),3.32*sin(pi*j/3),1.01),R(pi*j/3-pi/2),'barrel spoke')
            s.pivots[parts[i]]=[x,y,z]
        else:
            wheel(parts[i],x,y,z,t,mod,a,[0,.48,.464,.296][i],.252,
                  ['','brass','rose','brass'][i],6 if i==1 else 5,[0,.73,.619,.43][i])
        # Face the driver tooth with the midpoint of a mating tooth gap.
        s.group('17 Pinion %02d'%(i+1),(*target,z),R(a+pi-pi/p))
        s.add(s.gear(p,mod,post[i+1]*.85,.387,12),'palladium',label=str(p)+' tooth pinion')
        s.add(s.cyl(post[i+1]*1.255,.439,108),'steel',label='pinion collar')
    # The open balance sits above the train. Hairspring uses a rectangular
    # section, including two hairline bevels along its entire length.
    cx,cy=.043,-8.337
    s.group('18 Balance',(cx,cy,.903))
    s.add(s.turning(4.066,3.588,.337,.083,504,5),'rose',label='balance rim')
    s.add(s.turning(3.651,3.49,.16,.025,384,4),'gold',(0,0,-.021),I,'balance inner track')
    s.add(s.cyl(.64,.45,170),'gold',label='balance collet')
    for k in range(3):
        a=pi/2+k*2*pi/3
        s.add(s.billet(.387,3.21,.23,.064),'rose',polar(2.08,a,-.08),R(a-pi*.5),'balance arm')
    for k in range(12):
        a=pi/12+k*pi/6
        s.add(s.cyl(.142,.129,72),'steel',polar(3.843,a,.198),I,'timing mass')
        s.add(s.billet(.046,.155,.02,.007,2),'slot',polar(3.843,a,.266),R(a),'timing slit')
    s.add(s.arc(.533,.416,pi*20.75,.066,.098,.012,2624,4,3.275),'cobalt',(0,0,.287),I,'flat hairspring')
    s.add(s.cyl(.231,3.598,96),'steel',(0,0,-.872),I,'balance staff')
    s.add(s.cyl(.124,.204,80),'blued',polar(3.258,pi*20.75,.305),I,'hairspring stud')
    s.add(s.turning(.562,.222,.218,.035,132,4),'blued',(0,0,.263),I,'hairspring collet')
    s.pivots['18 Balance']=[cx,cy,.903]

    s.group('19 Anchor')
    s.add(s.beam([(2.12,-5.40,.28),(2.86,-5.13,.23),(3.2,-4.70,.105),(3.74,-4.42,.074)],
                 [.46,.24,.43],.16,.056,48,4),'palladium',label='pallet lever')
    s.add(s.billet(.382,.63,.244,.052),'ruby',(3.598,-4.595,.075),R(-.65),'pallet stone')
    s.add(s.cyl(.32,1.99,104),'cobalt',(2.65,-5.17,-.823),I,'anchor post')
    # Separate bridge bosses and seats frame the open train.
    s.group('20 Train bridges')
    def bridge(pts,w,z,h=.27,mat='satin',ridge='palladium'):
        s.add(s.beam([(x,y,z) for x,y in pts],w,h,.065,68,4),mat,label='milled bridge')
        s.add(s.beam([(x,y,z+h*.5+.009) for x,y in pts],[a*.727 for a in w],.022,.008,64,2),ridge,label='bridge flat')
    bridge([(-14.76,7.05),(-9.55,6.54),(-8.61,2.84),(-6.67,3.54)],[2.55,.97,1.48],1.044,.272,'satin','slate')
    bridge([(-6.68,3.55),(-4.17,3.81),(-4.84,10.63),(-6.97,14.26)],[1.42,.65,2.89],1.044,.272,'satin','slate')
    bridge([(12.95,7.51),(9.67,7.28),(7.25,2.82),(4.70,2.28)],[2.9,.88,1.13],.972,.248,'steel','slate')
    bridge([(4.70,2.28),(2.39,2.09),(3.38,8.86),(2.59,15.8)],[1.13,.65,3.52],.972,.248,'steel','slate')
    bridge([(15.6,-.84),(11.12,-.73),(9.76,-2.38),(7.14,-1.89)],[3.00,.96,1.24],.949,.229,'satin','slate')
    bridge([(7.14,-1.89),(6.01,-1.65),(4.68,-3.58),(5.28,-4.65)],[1.20,.67,1.12],.949,.229,'satin','slate')
    bridge([(5.28,-4.65),(6.36,-6.86),(9.38,-6.52),(13.8,-8.6)],[1.04,.88,2.42],.949,.229,'satin','slate')
    bridge([(-13.5,-8.0),(-10.3,-10.8),(-9.31,-7.97),(-6.80,-7.19)],[2.36,1.1,1.64],.724,.27,'steel','satin')
    for i in (0,2,3,4):
        x,y=centers[i]
        z=[1.18,0,1.102,1.079,1.079][i]
        r=[.88,0,.64,.581,.54][i]
        s.add(s.cyl(r*1.554,.234,136),'satin',(x,y,z-.114),I,'pivot shoulder')
        s.stone(x,y,z+.054,r)
    # Bearing pillars are outside the swept discs.
    for j,(x,y) in enumerate([(-11.25,5.82),(-5.31,9.35),(9.35,5.54),(10.27,-1.95),(8.48,-6.471)]):
        z=1.198 if j<2 else 1.095
        s.pin(x,y,z,.434,1.08*j)
    # Small auxiliary winding wheels, below the going train.
    # The first two are a second working pair. The other two are
    # independent winding wheels with clearance to the barrel teeth.
    kw_angle=atan2(.718-4.23,11.85-10.791)
    kw_xy=offset((10.791,4.23),polar(.054*(50+18),kw_angle,0))
    s.group('21 Keyless works')
    for k,(x,y,r,t,mod,z) in enumerate([(10.791,4.23,2.37,50,.108,-1.11),
                                        (*kw_xy,.712,18,.108,-1.11),
                                        (1.58,9.95,2.50,48,.12,-1.24),
                                        (-6.852,-7.118,2.31,41,.132,-1.22)]):
        ph=[kw_angle,kw_angle+pi-pi/18,.434,.651][k]
        s.add(s.gear(t,mod,r,.27,8),'brass',(x,y,z),R(ph),'intermediate rim')
        s.add(s.cyl(r+.017,.216,204),'satin',(x,y,z),I,'winding wheel')
        s.add(s.tor(r*.758,.038,156,12),'gold',(x,y,z+.104),I,'snailed edge')
        s.add(s.cyl(.37,z+1.91,84),'steel',(x,y,(z-1.91)*.5),I,'wheel post')
        s.pin(x,y,z+.152,min(.447,r*.57),.625+k*.404)
    # A spanning balance cock and regulator. Leave a clear view of the spring.
    s.group('22 Balance bridge')
    bridge([(-6.29,-7.18),(-3.87,-7.61),(-1.79,-8.82),(.043,-8.337)],[1.51,.509,.902],1.471,.173,'steel','blued')
    bridge([(.043,-8.337),(1.94,-7.91),(2.08,-6.28),(3.62,-5.98)],[.903,.417,.829],1.471,.173,'steel','blued')
    for x,y,r in [(-6.14,-7.22,.627),(3.61,-5.98,.455)]:
        s.add(s.cyl(r,.85,120),'steel',(x,y,1.076),I,'cock post')
        s.pin(x,y,1.561,r*.74,.828)
    s.stone(cx,cy,1.616,.542)
    s.add(s.arc(2.95,.978,2.487,.342,.131,.033,144,3),'gold',(cx,cy,1.502),I,'regulator sector')
    for k in range(11):
        a=1.086+k*.129
        s.add(s.billet(.057,.216 if k%5==0 else .128,.024,.006,2),'graphite',
              offset((cx,cy,1.575),polar(2.945,a,0)),R(a-pi/2),'regulator notch')
    s.stroke((cx,cy),(-1.279,-5.425),.174,.093,1.65,'palladium','index arm')
    # Back view. The winding weight is a sector, leaving half the movement visible.
    s.group('23 Rotor',(0,0,-3.344),X(pi)@R(-.436))
    s.add(s.arc(13.872,.084,pi-.084,3.881,.742,.121,476,5),'rose',label='oscillating mass')
    s.add(s.arc(13.803,.102,pi-.102,2.89,.082,.028,448,4),'satin',(0,0,.388),I,'rotor face')
    s.add(s.arc(15.146,.143,pi-.143,.182,.074,.026,400,4),'gold',(0,0,.43),I,'polished rotor border')
    for i in range(40):
        a=pi*(i+1.6)/42.2
        s.add(s.billet(.093,1.42,.042,.011,2),'ash',polar(13.814,a,.443),R(a-1.82),'rotor striping')
    for k in range(3):
        a=.258+1.313*k
        s.add(s.beam([(1.45,0,0),(4.43,.501,0),(7.68,1.12,0),(12.52,0,0)],
                     [2.383,.796,3.11],.58,.153,72,5),'steel',(0,0,0),R(a),'rotor web')
    s.add(s.cyl(2.59,.70,320),'palladium',label='rotor bearing')
    s.add(s.turning(2.274,1.125,.274,.057,288,4),'gold',(0,0,.346),I,'bearing race')
    for i in range(10):
        s.add(s.ball(.235,48,20),'blacksteel',polar(1.724,i*pi/5,.393),I,'ball bearing')
    s.pin(0,0,.408,.796,1.08)

def dial(s):
    s.group('30 Chapter ring')
    s.ring(17.81,12.755,.452,.072,1.331,'midnight','chapter carrier',864,6)
    s.add(s.rose(16.383,12.832,.222,.056,1536,116,104,8),'blue',(0,0,1.611),I,'basket guilloche')
    s.ring(17.593,16.283,.194,.034,1.618,'enamel','minutes lacquer',960,4)
    for r,e,z,mat in [(17.449,.047,1.747,'gold'),(16.351,.039,1.753,'gold'),
                        (16.214,.027,1.724,'steel'),(13.208,.04,1.738,'rose'),(13.075,.025,1.724,'gold')]:
        s.add(s.tor(r,e,912,16),mat,(0,0,z),I,'turned filet')
    s.ring(12.954,12.677,.322,.046,1.605,'rose','inner bezel',960,5)
    s.ring(12.785,12.579,.325,.033,1.396,'steel','inner chamfer',864,5)
    # Soft shadows from raised appliques instead of a printed dial.
    s.group('31 Minute track')
    for i in range(120):
        main=i%10==0;half=i%2
        a=-i*pi/60
        l=.853 if main else (.381 if half else .624)
        w=.252 if main else (.078 if half else .147)
        d=17.293-l/2
        s.add(s.billet(w,l,.076,min(.016,w*.3),2),'gold' if main else 'porcelain',
              (-d*sin(a),d*cos(a),1.744),R(a),'minute rail')
    s.group('32 Applied indices')
    for i in range(12):
        a=-i*pi/6
        for dx in ([-.51,.51] if i==0 else [0.]):
            d=14.772
            w=.754 if i not in [3,6,9] else 1.007
            loc=R(a)@np.array([dx,d,1.858])
            part=s.beam([(0,-1.235,0),(0,-.54,0),(0,.60,0),(0,1.235,0)],
                        [w*.653,w,1.242*w],[.18,.397,.269],.065,16,5)
            s.add(part,'gold',loc,R(a),'applied hour')
            s.add(s.billet(.393 if w<.9 else .62,1.835,.094,.035,4),'lume',loc+(0,0,.129),R(a),'hour lume')
    # An arched nameplate with independently machined letter strokes.
    s.group('33 Meridian cartouche')
    s.add(s.arc(11.52,pi*.316,pi*.684,3.62,.196,.058,224,4),'rose',(0,0,1.397),I,'plaque rim')
    s.add(s.arc(11.58,pi*.321,pi*.679,3.419,.294,.06,224,4),'midnight',(0,0,1.466),I,'lacquer plaque')
    letters={
      'M':[(0,0,0,1),(0,1,.5,.43),(.5,.43,1,1),(1,1,1,0)],
      'E':[(0,0,0,1),(0,1,.93,1),(0,.5,.73,.5),(0,0,.93,0)],
      'R':[(0,0,0,1),(0,1,.76,1),(.76,1,1,.80),(1,.80,1,.63),(1,.63,.754,.48),(.754,.48,0,.48),(.52,.48,1,0)],
      'I':[(.5,1,.5,0),(.21,1,.79,1),(.21,0,.79,0)],
      'D':[(0,0,0,1),(0,1,.67,1),(.67,1,1,.763),(1,.763,1,.237),(1,.237,.67,0),(.67,0,0,0)],
      'A':[(0,0,.5,1),(.5,1,1,0),(.226,.4,.774,.4)],
      'N':[(0,0,0,1),(0,1,1,0),(1,0,1,1)]
    }
    for i,ch in enumerate('MERIDIAN'):
        px=(i-3.5)*1.196-.367
        for x,y,u,v in letters[ch]:
            s.stroke((px+x*.728,10.381+y*1.046),(px+u*.728,10.381+v*1.046),.119,.074,1.647,'gold','letter '+ch,.018)
    for k in range(4):
        arm=[(0,.774 if k%2==0 else .623),(-.208,0),(0,-.052),(.208,0)]
        s.add(s.prism(.077,arm),'gold',(0,12.321,1.615),R(k*pi/2),'compass rose')
    for dx in [-1,1]:
        s.add(s.billet(.053,1.82,.042,.014,2),'gold',(dx*1.94,12.124,1.636),R(pi/2),'plaque flourish')

def hands(s):
    # Time setting 10:09:36. All hand pivots stay on the common axis.
    s.group('40 Cannon pinion')
    s.add(s.cyl(.502,4.247,176),'steel',(0,0,1.087),I,'minute spindle')
    s.add(s.turning(1.372,.444,1.604,.079,252,4),'rose',(0,0,1.483),I,'cannon')
    for hour in (True,False):
        deg=30*(10+9.6/60) if hour else 6*9.6
        length=11.916 if hour else 15.675
        z=2.302 if hour else 2.714
        width=1.493 if hour else 1.048
        group='41 Hours' if hour else '42 Minutes'
        s.group(group,(0,0,z),R(-radians(deg)))
        s.pivots[group]=[0,0,z]
        s.add(s.turning(1.365 if hour else 1.076,.461,.249,.045,232,5),'gold',label='hand tube')
        # Central ridge and the two bevels catch light independently.
        s.add(s.beam([(0,-1.847,0),(0,length*.095,0),(0,.648*length,0),(0,length,.012)],
                     [width*.46,width*1.546,width*.215],[.157,.179,.101],.044,56,5),'rose',label='hand blade')
        s.add(s.beam([(0,1.176,0),(0,length*.262,0),(0,.688*length,0),(0,length-.163,.02)],
                     [width*.747,width*.896,width*.118],.052,.022,44,4),'gold',(0,0,.091),I,'blade bevel')
        s.add(s.beam([(0,2.355,0),(0,length*.308,0),(0,.747*length,0),(0,length-.968,0)],
                     [width*.434,width*.537,width*.075],.045,.015,40,3),'lume',(0,0,.128),I,'hand lume')
        s.add(s.prism(.111,[(-width*.112,length-.09),(width*.112,length-.09),(0,length+.457)]),
              'gold',(0,0,-.048),I,'lancet point')
    s.group('43 Sweep seconds',(0,0,3.078),R(-radians(216)))
    s.pivots['43 Sweep seconds']=[0,0,3.078]
    s.add(s.turning(.819,.342,.174,.037,240,4),'steel',label='sweep hub')
    s.add(s.beam([(0,-4.696,0),(0,.635,0),(0,11.546,0),(0,16.918,0)],
                 [.247,.173,.078],.088,.025,32,3),'vermilion',label='sweep needle')
    s.add(s.turning(.787,.471,.127,.026,164,4),'vermilion',(0,-5.23,0),I,'seconds counterpoise')
    s.add(s.cyl(.554,.243,184),'gold',(0,0,.051),I,'axle cap')
    s.add(s.ball(.312,112,44),'blued',(0,0,.116),np.diag([1.,1.,.52]),'centre cabochon')

def bracelet(s):
    # Uniform arc-length spacing on the wrist ellipse. Each link is a
    # separate articulated group and the two halves meet at the clasp.
    a,b=34.27,24.26
    t0=math.asin(22.85/a)
    total=14
    theta=np.linspace(t0,pi,16385)
    yz=np.c_[a*np.sin(theta),-1.58+b*(np.cos(theta)-cos(t0))]
    length=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(yz,axis=0),axis=1))]
    h=length[-1]/total
    pin=np.column_stack([np.interp(np.arange(total+1)*h,length,col) for col in yz.T])
    rot=[]
    for k in range(total):
        t,d=pin[k+1]-pin[k]
        rot.append(X(atan2(d,t)))
    for flip,side in [(0.,'N'),(pi,'S')]:
        mirror=R(flip)
        s.group('50 Bracelet '+side)
        s.pins.append([[float(q*cos(flip)),float(z)] for q,z in pin])
        # The short end link covers the gap up to the turned case.
        p=mirror@np.array([0,20.45,-.697])
        s.add(s.billet(19.71,4.193,2.768,.527,6),'satin',p,mirror@X(-.29),'solid end link')
        s.add(s.billet(6.25,4.165,.391,.121,5),'steel',p+mirror@np.array([0,.317,1.377]),mirror@X(-.29),'end link mirror')
        for j in (-1,1):
            s.add(s.billet(1.477,4.15,.42,.12,5),'rose',p+mirror@np.array([4.007*j,.317,1.36]),mirror@X(-.29),'end link inlay')
        for k in range(total):
            v,u=pin[k],pin[k+1]; mid=.5*(v+u)
            top=mirror@np.array([0.,mid[0],mid[1]])
            w=[19.73,19.3,18.76,18.29,17.96,17.61][min(k,5)]
            name='51 '+side+' link %02d'%(k+1)
            s.group(name,top,mirror@rot[k],parent='50 Bracelet '+side)
            length_link=h-(.659 if k<8 else .565)
            edge=(w-9.63)*.5
            for j in [-1,1]:
                x=j*(w*.5-edge/2)
                # A slight crown, chamfered outside shoulder and relief at the joint.
                pts=[(0,-length_link*.49,-.103),(0,-length_link*.212,.137),
                     (0,length_link*.212,.137),(0,length_link*.49,-.103)]
                s.add(s.beam(pts,[edge*.924,edge*1.03,edge*.962],[2.437,3.035,2.44],.454,26,6),
                      'satin',(x,0.,-.041),I,'brushed shoulder')
                s.add(s.beam(pts,[.43,.716,.421],[.335,.228,.355],.086,24,4),
                      'steel',(x-j*(.5*edge-.583),0,1.103),I,'mirror bevel')
                s.add(s.billet(1.317,h-.748,2.69,.356,5),'rose',(4.008*j,-.115,.162),I,'rose link')
            # Pin at the incoming joint. Centres are offset within the shoulder pair.
            s.add(s.cyl(.477,w-.633,72),'ash',(0,-.497*h,-.126),Y(pi/2),'hinge pin')
            s.add(s.billet(6.257,h-.702,2.965,.431,6),'steel',(0,.166,.136),I,'centre link')
            s.add(s.billet(5.447,h-.972,.246,.105,4),'palladium',(0,.162,1.555),I,'centre facet')
            for j in [-1,1]:
                s.add(s.cyl(.426,.18,72),'steel',(j*(w/2-.158),-.307*h,-.118),Y(j*pi*.5),'end cap')
                s.add(s.cyl(.24,.035,64),'slate',(j*(w/2-.056),-.307*h,-.118),Y(j*pi*.5),'pin recess')
            if k==total-1:
                s.add(s.billet(17.32,h-.066,.477,.177,5),'satin',(0,.046,1.81),I,'clasp cover')
                s.add(s.billet(6.056,h-.216,.191,.056),'rose',(0,.046,2.096),I,'clasp centre')
                for j in [-1,1]:
                    s.add(s.billet(.73,3.72,1.636,.307),'steel',(8.91*j,-.11,0),I,'release button')
            if k>=total-3:
                s.add(s.billet(12.81,h+.032,.652,.168),'blacksteel',(0,0,-1.599),I,'folding blade')
    assert np.max(np.abs(np.array(s.pins[0])[-1]-np.array(s.pins[1])[-1]))<1e-8
    s.group('52 Clasp')
    s.add(s.cyl(.527,16.93,108),'steel',(0,0,float(pin[-1,1])),Y(pi/2),'closing pin')


def underplate(s):
    # Room between the movement plate and the swept plane of the oscillating mass.
    s.group('24 Rear train',(0,0,-2.359),X(pi))
    s.add(s.rose(16.02,.84,.132,.024,1040,104,76,12),'slate',(0,0,.052),I,'radial perlage')
    s.add(s.turning(16.14,15.557,.246,.054,632,4),'gold',(0,0,.131),I,'rear mainplate border')
    # Scalloped ratchet and reverse wheels with crossing sectors and pivots.
    reverse_a=atan2(1.89+2.30,7.139-4.719)
    reverse_m=hypot(1.89+2.30,7.139-4.719)/35
    for x,y,z,t,m,ph in [(-6.675,-3.549,.218,56,.17,-.30),(4.719,-2.30,.216,40,reverse_m,reverse_a),
                         (7.139,1.89,.216,30,reverse_m,reverse_a+pi-pi/30),(-3.37,9.80,.220,34,.114,.42)]:
        bore=(.5*t-1.14)*m-.345
        s.add(s.cyl(.42,.229,96),'blacksteel',(x,y,.157),I,'reverser arbor')
        s.add(s.gear(t,m,bore,.135,7),'brass',(x,y,z),R(ph),'ratchet teeth')
        s.add(s.cyl(bore+.027,.143,252),'ash',(x,y,z),I,'ratchet head')
        s.add(s.rose(bore-.127,.642,.083,.021,452,32,40,3),'palladium',(x,y,z+.078),I,'snailed ratchet')
        s.add(s.tor(bore-.117,.041,196,16),'gold',(x,y,z+.088),I,'ratchet rim')
        for k in range(6):
            a=ph+pi*k/3
            r=(bore-.687)*.5
            s.add(s.billet(.111,r,.043,.014,3),'ash',offset((x,y,z+.12),polar(bore-.34-r*.5,a,0)),R(a-pi/2),'ratchet flute')
        s.pin(x,y,z+.148,.528,ph+.27)
    curves=[
      [(-12.79,-6.9),(-13.04,-13.71),(4.41,-13.48),(9.965,-10.849)],
      [(-15.31,.13),(-13.67,7.184),(-10.49,9.2),(-7.035,12.811)],
      [(-12.92,6.539),(-6.011,5.448),(-2.352,2.412),(-.06,.177)],
      [(14.9,2.38),(11.794,6.901),(4.876,9.314),(1.365,14.13)],
      [(2.14,-13.617),(-.70,-9.40),(-.981,-4.169),(.606,-.604)]]
    for i,c in enumerate(curves):
        w=([2.12,4.684,2.4] if i<2 else [2.21,1.055,1.93])
        s.add(s.beam([(x,y,.285) for x,y in c],w,.25,.081,100,4),'steel',label='rear cotes bridge')
        s.add(s.beam([(x,y,.399) for x,y in c],[k*.805 for k in w],.042,.015,96,3),'satin',label='rear bridge face')
    for j,(x,y) in enumerate([(-12.603,-7.086),(-10.26,-9.677),(-14.181,3.061),
                                 (-7.413,12.172),(12.607,4.902),(1.047,13.512),(.391,-10.847)]):
        s.add(s.cyl(.722,.14,124),'rose',(x,y,.322),I,'rear cap setting')
        s.pin(x,y,.396,.474,j*1.23)
    for j,(x,y) in enumerate([(-5.062,-11.492),(-6.23,4.235),(8.231,7.990),(-.483,-6.515)]):
        s.add(s.cyl(.882,.127,124),'slate',(x,y,.371),I,'jewel surround')
        s.stone(x,y,.429,.482)
    s.add(s.cyl(1.845,.731,184),'steel',(0,0,.412),I,'winding hub')

def build(lod):
    s=Spec(lod)
    case(s); movement(s); underplate(s); dial(s); hands(s); bracelet(s)
    return {'quality':lod,'commands':s.ops,'instances':s.nodes,'groups':s.parents,
            'gear_train':s.drives,'pivots_mm':s.pivots,'bracelet_pins_mm':s.pins,
            'materials':METALS,'time':'10:09:36'}
