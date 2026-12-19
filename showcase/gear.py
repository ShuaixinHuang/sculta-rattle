"""Articulated assemblies. Each group keeps the same vertex indices in every pose."""
from math import sin, cos, pi
import numpy as np

def build(P, model):
    groups = []
    def part(*args):
        P(*args)
        groups.append(group)
    def dial(x,y,z,r,n):
        for j in range(n):
            a = 2*pi*j/n
            part(x+r*sin(a),y,z+r*cos(a),5.6*r/n,.14,.19*r,1 if j%3 else 3,1,a)
        part(x,y+.03,z,r,r*.4,r,0,1,pi/4)
        part(x,y-.08,z,.68*r,.17,.68*r,3,1,pi/4)
    group = -1
    if model == 3:
        part(0,0,3.9,3.1,1.14,3.33,0,1.26)
        part(0,0,1.42,3.52,1.98,2.1,2,.77)
        for j in range(7):
            part(0,-.07,1.78+j*.15,2.83,.99,.09,1 if j%3 else 0)
            part(0,-.98,.5+j*.16,1.22,.17,.09,3 if j==3 else 0)
        for s in (-1,1):
            part(s*1.27,-.62,3.65,.83,.49,2.01,2,.68,-s*.19)
            part(s*1.23,-.83,1.45,.68,.53,1.96,1,.52,-s*.22)
            for j in range(8):
                part(s*1.38,-.92,3.09+j*.18,.41,.1,.085,1,1,s*.22)
                part(s*1.07,-1.13,.71+j*.16,.32,.08,.08,0,1,s*.27)
            for j in range(4):
                part(s*(.32+j*.36),.72,3.96,.18,.16,2.24,2 if j%2 else 1,1,s*.1)
        for r in (.47,.74,.99):
            dial(0,-.74-r*.18,3.99,r,24)
        part(0,-1.09,3.99,.58,.2,.58,3,1,pi/4)
        for finger,(x,z,lengths) in enumerate(digits):
            for link,length in enumerate(lengths):
                group = finger*3+link
                width = [.78,.81,.77,.66,.89][finger]*(1-.09*link)
                part(x,0,z+length*.5,width,.75,length*.93,0,.94)
                part(x,0,z,width*1.12,.71,.29,1)
                for side in [-1,1]:
                    part(x+side*width*.48,0,z,.11,.46,.42,2)
                    part(x+side*width*.56,0,z,.06,.21,.21,3)
                    part(x+side*width*.39,-.32,z+length*.54,.11,.21,length*.56,2,.7)
                part(x,-.39,z+length*.54,width*.7,.16,length*.65,1,.82)
                part(x,.38,z+length*.54,width*.88,.19,length*.76,2,.77)
                for j in range(4):
                    part(x,-.48,z+length*(.36+j*.12),width*.5,.055,.044,0 if j!=2 else 3)
                    part(x,.49,z+length*(.36+j*.12),width*.52,.055,.04,0)
                if link==len(lengths)-1:
                    part(x,0,z+length-.04,width*.89,.67,.24,2,.63)
                    part(x,-.36,z+length-.08,width*.52,.11,.1,3)
                z += length
    elif model == 4:
        part(0,0,2,.45,.52,3.35)
        for j in range(16):
            part(0,0,.48+j*.131,.61,.64,.086,1 if j%4==0 else 2,1,.13)
        part(0,0,5.84,1.23,.48,6.05,1,.035)
        part(0,-.28,5.62,.76,.16,5.6,2,.045)
        part(0,-.38,5.38,.23,.08,5.21,3,.04)
        for s in [-1,1]:
            for j in range(36):
                part(s*(.61-.015*j),-.2,3.08+.153*j,.09,.12,.145,3 if j%5 else 2)
            group=s+2
            for j in range(12):
                q=j*.148
                part(s*(.33+q),0,2.8+q*.45,.25,.59,.94-.06*j,2,.63,-s*.31)
                part(s*(.33+q),-.34,2.8+q*.45,.12,.13,.54-.033*j,1,1,-s*.31)
                part(s*(.33+q),-.43,2.75+q*.45,.072,.09,.18,3)
            for j in range(7):
                part(s*(.78+.17*j),0,3.34+.085*j,.22,.38,1.86-.19*j,1,.09,s*.38)
            group=-1
        for j in range(4):
            dial(0,-.53-.15*j,2.88,.92-j*.18,32)
        dial(0,-.39,.43,.41,24)
        for j in range(20):
            part(0,-.37,3.72+j*.17,.41-j*.016,.08,.078,0,1,.62)
    else:
        group=0
        part(0,0,4.36,3,4,1.9,0,.83)
        for s in [-1,1]:
            for j in range(9):
                part(s*.78,-1.76+j*.47,5+.28*sin(j*pi/8),1.58,.45,.83,2,.72,-s*.29)
                part(s*.78,-1.76+j*.47,5.49+.28*sin(j*pi/8),.74,.22,.11,1,1,-s*.29)
            dial(s*.68,-2.18,4.56,.45,16)
            part(s*.68,-2.42,3.74,.36,.63,1.25,1,.32,-s*.35)
            for j in range(3):
                group = (j+1)*s
                y = (j-1)*1.76
                part(s*2,y,4.83,.83,.78,2.6,0,.88,s*.93)
                part(s*2,y-.32,5.11,.68,.35,2.52,2,.76,s*.93)
                part(s*3.5,y,4.02,.91,1,3.45,1,.57,-s*.31)
                part(s*3.5,y-.49,4.02,.63,.24,3.28,2,.54,-s*.31)
                part(s*4.03,y,2.21,.31,.67,1.34,0,2.2,-s*.19)
                for h in range(9):
                    part(s*(3.16+.082*h),y-.68,5.06-h*.25,.38,.15,.12,0,1,s*.27)
                    part(s*(1.56+.16*h),y-.56,4.79+h*.12,.13,.14,.33,3 if h%3==0 else 0,1,s*.82)
                dial(s*3,y-.69,5.57,.56,20)
            group=0
        for j in range(5):
            part(0,.45+j*.33,6.04+j*.34,.34,.54,1.23,2,.14)
    return np.array(groups)

digits = [(-1.45,5.31,[1.27,.99,.79]),(-.48,5.48,[1.44,1.08,.86]),
          (.48,5.38,[1.36,.96,.78]),(1.4,5.21,[1.05,.77,.64]),
          (-1.35,3.18,[1.5,1.21])]

def articulate(out, groups, model, u, turn):
    if model==3:
        for i,(x,z,lengths) in enumerate(digits):
            grip = sin(pi*min(1,max(0,(u-.026*(4-i))*1.16)))**4
            for j in reversed(range(len(lengths))):
                mask = (groups>=i*3+j)&(groups<i*3+3)
                pivot=[x,0,z+sum(lengths[:j])-4.6]
                if i==4:
                    turn(mask,pivot,(0,2),(.91 if j==0 else -.43)-grip*(1.07 if j==0 else .6))
                    turn(mask,pivot,(1,2),.41+grip*.35)
                else:
                    turn(mask,pivot,(1,2),grip*[1.35,1.62,1.11][j]+.04)
                    if j==0:
                        turn(mask,pivot,(0,2),(.16,.04,-.06,-.19)[i]*(1-grip))
    elif model==4:
        for side in (-1,1):
            turn(groups==2+side,[0,0,-1.8],(0,2),-side*.94*cos(pi*u)**6)
    else:
        for j in [-3,-2,-1,1,2,3]:
            phase=4*pi*u+(pi if (j<0)^(abs(j)==2) else 0)
            mask=groups==j
            turn(mask,[np.sign(j)*1.2,(abs(j)-2)*1.76,-.22],(0,1),np.sign(j)*(.26*sin(phase)+.38*(abs(j)-2)))
            out[mask,:,2]+=.69*max(0,cos(phase))
