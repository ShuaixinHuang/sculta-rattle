# SPDX-License-Identifier: GPL-3.0-or-later
"""Check four train and two winding pairs. Use the maximum tooth section, not the bevel."""
from pathlib import Path
from math import hypot
import numpy as np,json,sys
from shapely.geometry import Polygon
from shapely.affinity import rotate
from mesh import read_obj

def inspect(d):
    path=Path(d);p=json.loads((path/'plan.json').read_text());gears={}
    for group,i,m,t,rot,nm in p['instances']:
        op=p['commands'][i]
        if op['args'][0]!='gear':continue
        data,_=read_obj(path/f'{i:04}.obj')
        k=len(data)//8
        parent=p['groups'][group]
        R=np.array(parent['R']);centre=R@np.array(t)+parent['T']
        xy=data[k:2*k]@np.array(rot).T@R.T+centre
        g=Polygon(xy[:,:2])
        assert g.is_valid
        gears[group,int(op['args'][1])]=(g,centre,float(op['args'][3]))
    pairs=[(e['driver'],e['teeth'],'17 Pinion %02d'%(k+1),e['pinion']) for k,e in enumerate(p['gear_train'])]
    pairs+=[('21 Keyless works',50,'21 Keyless works',18),('24 Rear train',40,'24 Rear train',30)]
    allg=[]
    for name,za,mate,zb in pairs:
        pa,ca,ma=gears[name,za];pb,cb,mb=gears[mate,zb]
        distance=hypot(*(ca-cb)[:2])
        assert abs(ma-mb)<1e-10 and abs(distance-ma*(za+zb)*.5)<1e-9 and abs(ca[2]-cb[2])<1e-9
        air=[];overlap=[]
        for i in range(25):
            a=rotate(pa,i*360/(za*24),origin=tuple(ca[:2]))
            b=rotate(pb,-i*360/(zb*24),origin=tuple(cb[:2]))
            air.append(a.distance(b))
            overlap.append(a.intersection(b).area)
        allg.append(dict(wheel=name,mate=mate,driver_teeth=za,pinion_teeth=zb,module_mm=ma,axis_distance_mm=distance,
            z_mm=float(ca[2]),sample_count=len(air),min_gap_mm=min(air),max_gap_mm=max(air),max_overlap_mm2=max(overlap)))
    return allg
if __name__=='__main__':print(json.dumps(inspect(sys.argv[1]),ensure_ascii=False))
