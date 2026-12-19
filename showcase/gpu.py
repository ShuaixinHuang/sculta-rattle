"""Run inside Blender. Usage: blender -b -t 4 --python-exit-code 1 -P showcase/gpu.py"""
import os, sys, math, time
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path('showcase').resolve()))
from models import models, f
from motion import pose
from choreography import formation

bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene
s.render.engine='CYCLES'
test=os.getenv('LOCAL_SMOKE')=='1'
if not test:
    prefs=bpy.context.preferences.addons['cycles'].preferences
    for backend in ['OPTIX','CUDA']:
        try:
            prefs.compute_device_type=backend
            prefs.refresh_devices()
            for d in prefs.devices:
                d.use=d.type==backend
            devices=[d.name for d in prefs.devices if d.use]
            if devices:
                print('Using',backend,devices,flush=True)
                break
        except (TypeError,RuntimeError):
            continue
    else:
        raise RuntimeError('No OptiX or CUDA device. Stopping before rendering.')
    s.cycles.device='GPU'
s.cycles.samples=3 if test else 12
s.cycles.use_denoising=not test
s.cycles.max_bounces=3
s.render.resolution_x=s.render.resolution_y=420 if test else 864
s.render.resolution_percentage=100
s.render.image_settings.file_format='PNG'
s.render.use_persistent_data=True
s.world=bpy.data.worlds.new('Midnight')
s.world.color=(.006,.012,.029)
s.view_settings.view_transform='AgX'
def aim(o,target=(0,0,0)):
    o.rotation_euler=(Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add()
cam=bpy.context.object
cam.data.type='ORTHO'
s.camera=cam
for loc,color,power,width in [((-5,-6,8),(1,.9,.76),1500,5),((5,-4,2),(.38,.72,1),920,4),((2,3,5),(.1,.65,1),2200,4),((-4,1,-3),(.65,.24,1),940,3)]:
    bpy.ops.object.light_add(type='AREA',location=loc)
    lamp=bpy.context.object
    lamp.data.energy=power
    lamp.data.color=color
    lamp.data.size=width
    aim(lamp)
def material(rgb):
    mat=bpy.data.materials.new(str(rgb))
    mat.use_nodes=True
    bs=mat.node_tree.nodes.get('Principled BSDF')
    rgba=tuple((float(v)/255)**2.2 for v in rgb)+(1.,)
    bs.inputs['Base Color'].default_value=rgba
    bs.inputs['Metallic'].default_value=.68
    bs.inputs['Roughness'].default_value=.29
    if rgb[0]==161:
        bs.inputs['Emission Color'].default_value=rgba
        bs.inputs['Emission Strength'].default_value=3.0
    return mat
directory=Path('build/gpu')
directory.mkdir(parents=True,exist_ok=True)
obj=None
previous=None
def frame(n,path):
    global obj,previous
    cut=n//75
    u=(n%75)/75
    k=[0,3,4,5,1,3,2,0][cut]
    v,c,_=models[k]
    if cut==7:
        v,c=formation(models,u)
    else:
        v=pose(v,k,cut,.48+.52*u if cut==5 else u)
    coords=v.reshape(-1,3)
    if cut!=previous:
        if obj:
            old=obj.data
            bpy.data.objects.remove(obj,do_unlink=True)
            bpy.data.meshes.remove(old)
        mesh=bpy.data.meshes.new('Armor')
        faces=[(face+8*j).tolist() for j in range(len(v)) for face in f]
        mesh.from_pydata(coords.tolist(),[],faces)
        mesh.update()
        obj=bpy.data.objects.new('Armor',mesh)
        s.collection.objects.link(obj)
        palette={}
        for j,color in enumerate(c):
            key=tuple(color)
            if key not in palette:
                palette[key]=len(palette)
                mesh.materials.append(material(key))
            for q in range(6):
                mesh.polygons[6*j+q].material_index=palette[key]
        bevel=obj.modifiers.new('Machined edges','BEVEL')
        bevel.width=.024 if cut!=7 else .008
        bevel.segments=2
        bevel.affect='EDGES'
        obj.modifiers.new('Normals','WEIGHTED_NORMAL')
        previous=cut
    else:
        obj.data.vertices.foreach_set('co',coords.astype('f').ravel())
        obj.data.update()
    angle=[.62-.98*u,-.58+u,.6*math.cos(6*u),1.2-2*u,.67+.18*math.sin(6*u),math.pi+.8*(1-u),.65*math.cos(6*u),0][cut]
    target=Vector((0,0,[0,.65,0,0,0,1,0,0][cut]))
    cam.location=target+Vector((17*math.sin(angle),-17*math.cos(angle),[3,3,1,9,6,3,2,1][cut]))
    cam.data.ortho_scale=[12,10.2,10.6,12,12,9.6,10.5,12][cut]
    aim(cam,target)
    obj.rotation_euler.y=.55*math.sin(u*6.283) if k==4 else 0
    s.render.filepath=str(path.resolve())
    bpy.ops.render.render(write_still=True)
start=time.monotonic()
frame(116,directory/'preview.png')
print('Preview ready:',directory.resolve(),round(time.monotonic()-start,1),'s',flush=True)
if not test and os.getenv('PREVIEW_ONLY')!='1':
    for n in range(600):
        path=directory/f'{n:04d}.png'
        if path.exists() and path.read_bytes().endswith(b'IEND\xaeB\x60\x82'):
            continue
        frame(n,path)
        if n%10==0:
            print('Progress',n+1,'/600',flush=True)
