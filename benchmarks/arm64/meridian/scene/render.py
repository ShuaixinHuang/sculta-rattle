#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Inspect assembled GLBs via Mitsuba CPU rendering. Internal coordinates are mm.
from glbread import GLB
import numpy as np,math,sys,os,time
from math import pi,sin,cos
import mitsuba as mi,drjit as dr
mi.set_variant('scalar_rgb')
dr.set_thread_count(int(os.getenv('THREADS','6')))
T=mi.ScalarTransform4f
def flatten(obj,view):
    by={}
    for group,name,mat,m,prim,_ in obj.instances():
        if view in ('caliber','back') and int(group[:2])>=50:continue
        if view=='caliber' and int(group[:2]) not in range(10,23):continue
        if mat=='glass' and os.getenv('GLASS','1')=='0':continue
        att=prim['attributes'];r=m[:3,:3];a=m[:3,3]
        coords=(obj.read(att['POSITION'])@r.T+a)*1000.
        normals=obj.read(att['NORMAL'])@np.linalg.inv(r)
        normals/=np.linalg.norm(normals,axis=1,keepdims=True)
        faces=obj.read(prim['indices']).reshape((-1,3)).astype('i4')
        p,n,f,sz=by.setdefault(mat,([],[],[],[0]))
        p.append(coords.astype('f'));n.append(normals.astype('f'));f.append(faces+sz[0]);sz[0]+=len(coords)
    for key,(pos,nor,faces,_) in by.items():
        yield key,np.vstack(pos),np.vstack(nor),np.vstack(faces)
def material(name,rgba,metal,rough):
    rgb=np.array(rgba[:3]); col=rgb.tolist()
    if name=='glass':
        opts={'type':'thindielectric','int_ior':1.165,'ext_ior':1.}
    elif metal>.74:
        opts={'type':'roughconductor','material':'none','distribution':'ggx','alpha':max(.047,rough**1.7),
              'specular_reflectance':{'type':'rgb','value':col}}
    else:
        opts={'type':'roughplastic','distribution':'ggx','alpha':max(.062,rough**1.43),
              'diffuse_reflectance':{'type':'rgb','value':col}}
        if name=='ruby':opts['diffuse_reflectance']['value']=[.56,.007,.044]
    return mi.load_dict(opts)
def studio():
    # A continuous studio reflection field, with warm and cool softboxes.
    u=np.linspace(0,1,1024,endpoint=False)[None,:]*2*pi
    t=(np.arange(512)[:,None]+.5)*pi/512
    d=np.stack([-np.sin(u)*np.sin(t),np.cos(t)+u*0,np.cos(u)*np.sin(t)],axis=2)
    env=np.ones_like(d)*[.195,.211,.237]
    def spot(direction,w,h,lum,col,roll):
        e=np.asarray(direction);e=e/np.linalg.norm(e)
        x=np.cross(e,[0,1,0]);x/=np.linalg.norm(x);y=np.cross(x,e)
        a=x*cos(roll)+y*sin(roll);b=y*cos(roll)-x*sin(roll)
        z=d@e;xx=d@a;yy=d@b
        m=np.maximum(.01,z)
        return np.exp(-((abs(xx/m)/w)**10+(abs(yy/m)/h)**10))[:,:,None]*np.asarray(col)*lum*(z>0)[:,:,None]
    env+=spot([-.73,.67,.95],.61,.47,6.1,[1,.91,.79],.30)
    env+=spot([.90,-.12,.34],.23,.95,4.9,[.79,.90,1],-.12)
    env+=spot([-.93,-.44,.2],.195,1.14,3.27,[.76,.86,1],.35)
    env+=spot([.13,.93,-.24],.86,.26,4.68,[1,.91,.78],-.15)
    env+=spot([.2,-.77,.68],1.04,.145,2.44,[1,.93,.89],.34)
    env+=spot([.246,.183,1],.26,.83,1.1,[.91,.95,1],-.72)
    env+=spot([.23,-.77,-.56],.94,.46,1.09,[.94,.97,1],.13)
    env+=spot([-.08,-.12,.98],.28,.141,.93,[.95,.975,1],.61)
    env+=spot([-.35,-.06,.88],.38,.78,.60,[.98,.97,1],-.55)
    env+=spot([.40,.8,-.66],.7,.48,.83,[.96,.97,1],-.13)
    return mi.Bitmap(env.astype('f'))
def render(file,out,which,w,h,spp):
    gl=GLB(file)
    settings={'front':([3,-10,154],[1.,0,0],[0,1,0],52),
              'three':([62,-62,148],[1.,-4.6,-6.2],[-.32,1,.02],65),
              'whole':([90,-114,170],[0.,0,-18.5],[.12,1,.02],76),
              'back':([-5,-10,-154],[1.,0,0],[0,1,0],55),
              'side':([184,-96,44],[0,0,-20],[0,0,1],90),
              'caliber':([6,-8,124],[0,0,0],[0,1,0],35.6),
              'heart':([19,-37,92],[0,-4,1.2],[0,1,0],29)}
    eye,target,up,width=settings[which]
    fov=math.degrees(2*math.atan(.5*float(os.getenv('WIDTH',width))/np.linalg.norm(np.subtract(eye,target))))
    sensor={'type':'perspective','to_world':T.look_at(origin=eye,target=target,up=up),
        'fov':fov,'fov_axis':'x','sampler':{'type':'stratified','sample_count':spp},
        'film':{'type':'hdrfilm','width':w,'height':h,'pixel_format':'rgb','rfilter':{'type':'gaussian'}}}
    scene={'type':'scene','integrator':{'type':'path','max_depth':8,'rr_depth':4},'cam':sensor,
           'sky':{'type':'envmap','bitmap':studio(),'scale':float(os.getenv('POWER','1.0'))}}
    table={m['name']:m['pbrMetallicRoughness'] for m in gl.doc['materials']}
    for nm,p,n,f in flatten(gl,which):
        mesh=mi.Mesh(nm,len(p),len(f),has_vertex_normals=True,has_vertex_texcoords=False)
        a=mi.traverse(mesh)
        a['vertex_positions']=p.ravel()
        a['faces']=f.ravel()
        a['vertex_normals']=n.ravel()
        a.update()
        q=table[nm]
        mesh.set_bsdf(material(nm,q['baseColorFactor'],q['metallicFactor'],q['roughnessFactor']))
        scene['m_'+nm]=mesh
    z=5.1 if which=='back' else (-3 if which=='caliber' else -46.14)
    scene['surface']={'type':'rectangle','to_world':T.translate([0.,0.,z])@T.rotate([1,0,0],180 if which=='back' else 0)@T.scale([1800.,1800.,1.]),
                     'bsdf':{'type':'diffuse','reflectance':{'type':'rgb','value':[.016,.023,.037]}}}
    st=time.time()
    ss=mi.load_dict(scene)
    print(which,'scene ready',round(time.time()-st,3),flush=True)
    image=mi.render(ss,spp=spp,seed=101)
    # Linear radiance to filmic sRGB, applied directly to the camera output.
    raw=np.array(image)
    v=raw*float(os.getenv('EXPOSURE','.88'))
    mapped=(v*(2.51*v+.03))/(v*(2.43*v+.59)+.14)
    mi.Bitmap(mapped.astype('f')).convert(mi.Bitmap.PixelFormat.RGB,mi.Struct.Type.UInt8,True).write(out)
    print(out,time.time()-st,flush=True)
if __name__=='__main__':render(*sys.argv[1:4],*map(int,sys.argv[4:7]))
