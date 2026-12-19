"""Original snap choreography, an energy wave, and a six-unit formation."""
from math import pi, sin, cos
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

def ease(x):
    x = min(1.,max(0.,x))
    return x*x*(3-2*x)

def snap(groups, u, turn):
    from gear import digits
    load = ease((u-.04)/.38)
    release = ease((u-.60)/.027)
    relax = ease((u-.81)/.23)
    # Joint rotations are relative to the preceding finger segment.
    ready = [[.24,.26,.14],[.85,1.1,1.15],[1.28,1.56,.97],[1.4,1.55,1.03],[.55,.56]]
    finish = [[.13,.11,.08],[1.58,1.38,.68],[1.33,1.59,.95],[1.37,1.58,1.06],[.26,.14]]
    for i,(x,z,lengths) in enumerate(digits):
        flex = np.array(ready[i])*(1-release)+np.array(finish[i])*release
        bend = .06+(flex-.06)*load*(1-.48*relax)
        spread = [.19,.04,-.04,-.17,.89][i]*(1-load)
        spread += load*([.23,.03,-.04,-.1,-.31][i]+release*[.18,0,0,0,.92][i])
        for j in reversed(range(len(lengths))):
            mask=(groups>=3*i+j)&(groups<3*i+3)
            pivot=[x,0,z+sum(lengths[:j])-4.6]
            turn(mask,pivot,(1,2),bend[j])
            if j==0:
                turn(mask,pivot,(0,2),spread)

def formation(models,u):
    from motion import pose
    meshes, colors = [], []
    for n,k in enumerate([0,1,2,3,4,5]):
        v,c,_=models[k]
        v=pose(v,k,0,u)
        h=[.18,.63,-.32,-.3,-.12,-.55][n]+.21*sin(2*pi*u)
        v=v@np.array([[cos(h),sin(h),0],[-sin(h),cos(h),0],[0,0,1]])
        row,col=divmod(n,3)
        arrival=ease((u-.042*n)/.24)
        offset=[(col-1)*3.42+(1-arrival)*(1 if col else -1)*9,0,(.5-row)*4.52]
        meshes.append(v*[.34,.31,.33,.39,.4,.33][k]+offset)
        colors.append(c)
    return np.concatenate(meshes),np.concatenate(colors)

def effects(image,k,u,origin,tint,final=False):
    x,y=origin
    overlay=Image.new('RGBA',image.size)
    d=ImageDraw.Draw(overlay)
    if k==3 and not final:
        delta=u-.62
        charge=ease((u-.12)/.44)
        if delta<0:
            radius=54-43*charge
            for j in range(3):
                angle=540*u+j*120
                d.arc((x-radius,y-radius,x+radius,y+radius),angle,angle+77,(*tint,int(230*charge)),4)
            d.ellipse((x-7,y-7,x+7,y+7),(210,255,255,int(250*charge)))
        else:
            t=delta/.38
            radius=15+735*(1-(1-t)**2)
            for j in range(3):
                r=radius*(1-j*.08)
                d.ellipse((x-r,y-r,x+r,y+r),(0,0,0,0) if j==0 else None,(*tint,int(240*(1-t))),6-j)
            for j in range(90):
                angle=j*2.399
                r=radius*(.33+.67*((j*47)%89)/89)
                dx,dy=cos(angle),sin(angle)
                d.line((x+r*dx,y+r*dy,x+1.1*r*dx,y+1.1*r*dy),(174,238,255,int(255*(1-t))),2+j%3)
            r=max(0,67-370*t)
            d.ellipse((x-r,y-r,x+r,y+r),(220,252,255,int(250*(1-t))))
    else:
        t=u if final else (u*2)%1
        r=35+580*t
        for j in range(6):
            angle=j*60+65*u
            d.arc((x-r,y-r,x+r,y+r),angle,angle+42,(*tint,int(155*(1-t))),3)
        if k==4:
            a=.54*sin(2*pi*u)
            d.line((x,y,x+sin(a)*325,y-cos(a)*325),(255,199,219,210),4)
    image.paste(overlay,(0,0),overlay)
    glow=overlay.resize((225,225)).filter(ImageFilter.GaussianBlur(3)).resize(image.size)
    image.paste(glow,(0,0),glow)
