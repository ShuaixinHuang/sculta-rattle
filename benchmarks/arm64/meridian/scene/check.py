# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit closed topology on source IDs, then validate the packed scene after float conversion."""
from pathlib import Path
import sys,json,hashlib
from collections import defaultdict
import numpy as np
from mesh import read_obj,triangles
from glbread import GLB
def shape(v,chunks):
    # Test the format delivered to the renderer, keeping OBJ vertex identity
    # across hard edges. GLB itself intentionally separates hard normals.
    p=((v.astype('f')*np.float32(.001)).astype('d'))*1000
    f=np.vstack([triangles(a) for _,a in chunks])
    first=f.ravel();second=f[:,[1,2,0]].ravel()
    low=np.minimum(first,second).astype('int64');high=np.maximum(first,second)
    key=low*len(v)+high
    pos=key[first<second];neg=key[first>second]
    pos.sort();neg.sort()
    closed=bool(np.array_equal(pos,neg) and (np.diff(pos)>0).all() and len(pos)*2==len(key))
    used=bool(np.all(np.bincount(first,minlength=len(v))>0))
    a,b,c=(p[f[:,k]] for k in range(3))
    cross=np.cross(b-a,c-a)
    volume=float(np.einsum('ij,ij->',a,cross)/6)
    area=float(np.min(np.linalg.norm(cross,axis=1))*.5)
    return closed,used,area,volume,len(f)
def obj_audit(folder,other=None):
    path=Path(folder)
    plan=json.loads((path/'plan.json').read_text())
    if other: assert plan==json.loads((Path(other)/'plan.json').read_text())
    faults=[];tot=0;minarea=1e9;maxdelta=0;changed=0;identical=0
    for i,cmd in enumerate(plan['commands']):
        filename=f'{i:04d}.obj'
        v,chunks=read_obj(path/filename)
        if other:
            v2,c2=read_obj(Path(other)/filename)
            assert len(chunks)==len(c2) and v2.shape==v.shape
            for (n1,f1),(n2,f2) in zip(chunks,c2):
                assert n1==n2 and np.array_equal(f1,f2),(i,cmd)
            delta=np.abs(v2-v)
            maxdelta=max(maxdelta,float(delta.max()))
            changed+=int(np.count_nonzero(delta))
            if (path/filename).read_bytes()==(Path(other)/filename).read_bytes():identical+=1
        closed,used,area,volume,t=shape(v,chunks)
        if not (closed and used and area>0 and volume>0):
            faults.append([i,cmd['label'],cmd['args'][0],closed,used,area,volume])
        tot+=t
        minarea=min(area,minarea)
    return dict(unique_triangles=tot, definitions=len(plan['commands']),topology_errors=faults,
            smallest_triangle_mm2=minarea,compared=bool(other),identical_obj_files=identical,
            different_coordinate_values=changed,max_abs_position_delta_mm=maxdelta)
def parse_scene(path):
    glb=GLB(path)
    doc=glb.doc
    unique=set()
    maxerr=0.;total=0;count=0;uniq_t=0;limits=defaultdict(list)
    low=np.full(3,np.inf);high=np.full(3,-np.inf)
    for g,n,m,t,pr,i in glb.instances():
        assert np.linalg.det(t[:3,:3])>0
        pos=glb.read(pr['attributes']['POSITION'])
        norm=glb.read(pr['attributes']['NORMAL'])
        idx=glb.read(pr['indices'])
        if i not in unique:
            unique.add(i)
            assert np.isfinite(pos).all() and np.isfinite(norm).all() and len(pos)==len(norm)
            assert len(idx)%3==0 and np.max(idx)<len(pos)
            if 'TEXCOORD_0' in pr['attributes']:
                uv=glb.read(pr['attributes']['TEXCOORD_0'])
                assert len(uv)==len(pos) and np.isfinite(uv).all()
            maxerr=max(maxerr,float(np.max(np.abs(np.linalg.norm(norm,axis=1)-1))))
            uniq_t+=len(idx)//3
        world=(pos @ t[:3,:3].T+t[:3,3])*1000.
        lo=world.min(axis=0);hi=world.max(axis=0)
        low=np.minimum(low,lo);high=np.maximum(high,hi)
        limits[g].append((n,float(lo[2]),float(hi[2])))
        total+=len(idx)//3
        count+=1
    ex=doc['extras']
    assert (len(unique),count,total,uniq_t)==(ex['definitions'],ex['instances'],ex['triangles_drawn'],ex['unique_triangles'])
    assert maxerr<1e-5
    def z(g,tag='',omit=None):
        a=[(y,w) for n,y,w in limits[g] if tag in n and (omit is None or omit not in n)]
        return min(x[0] for x in a),max(x[1] for x in a)
    gaps={'indices_to_hour':z('41 Hours')[0]-z('32 Applied indices')[1],
          'hour_to_minute':z('42 Minutes')[0]-z('41 Hours')[1],
          'minute_to_seconds':z('43 Sweep seconds')[0]-z('42 Minutes')[1],
          'seconds_to_sapphire':z('02 Sapphire','front')[0]-z('43 Sweep seconds')[1],
          'rotor_to_rear_sapphire':z('23 Rotor')[0]-z('02 Sapphire','display')[1],
          'rotor_to_rear_train_excluding_hub':z('24 Rear train',omit='winding hub')[0]-z('23 Rotor')[1]}
    rail=z('30 Chapter ring','minutes lacquer')[1]-z('31 Minute track')[0]
    assert min(gaps.values())>0 and rail>0
    out={'instances':count,'materials':len(doc['materials']),'triangles_drawn':total,'max_normal_length_error':maxerr,
         'triangles_unique':uniq_t,'internal_xyz_size_mm':(high-low).tolist(),'axial_gaps_mm':gaps,'minute_track_inset_mm':rail,
         'buffer_sha256':hashlib.sha256(memoryview(glb.buf)[glb.o:]).hexdigest(),'geometry_sha256':ex['geometry_sha256']}
    # The only intentional metadata differences are generator, engine hashes and scene name.
    del doc['asset']['generator'],doc['extras']['engines'],doc['scenes'][0]['name']
    out['structure_sha256']=hashlib.sha256(json.dumps(doc,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return out
def verify(path,other):
    from gearcheck import inspect
    source=obj_audit(path,other)
    assert not source['topology_errors'],source
    a=parse_scene(str(path)+'.glb')
    b=parse_scene(str(other)+'.glb')
    if source['max_abs_position_delta_mm']!=0:
        assert not obj_audit(other)['topology_errors']
    gears=inspect(path)
    assert all(i['min_gap_mm']>0 and i['max_overlap_mm2']==0 for i in gears)
    assert a['instances']==b['instances'] and a['triangles_drawn']==b['triangles_drawn']
    assert a['triangles_unique']==source['unique_triangles']
    assert source['max_abs_position_delta_mm']<1e-6
    return dict(source=source,scenes={Path(path).name:a,Path(other).name:b},gear_pairs=gears,glb_buffers_identical=a['buffer_sha256']==b['buffer_sha256'],
                layout_identical=a['structure_sha256']==b['structure_sha256'])
if __name__=='__main__':
    if len(sys.argv)==2:print(json.dumps(obj_audit(sys.argv[1]),indent=2))
    else:print(json.dumps(verify(*sys.argv[1:]),indent=2))
