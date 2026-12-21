#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare final uncompressed vertex attributes and texture bytes without discarding seams."""
from glbread import GLB
from pathlib import Path
import sys,json,numpy as np
def attributes(left,right):
    a=GLB(left);b=GLB(right)
    assert a.doc['accessors']==b.doc['accessors']
    assert a.doc['bufferViews']==b.doc['bufferViews']
    assert a.doc['materials']==b.doc['materials']
    assert a.doc['nodes']==b.doc['nodes']
    assert a.doc['meshes']==b.doc['meshes']
    attrs={};used=set()
    for m in a.doc['meshes']:
        q=m['primitives'][0]
        for label,ind in list(q['attributes'].items())+[('indices',q['indices'])]:
            if ind in used:continue
            used.add(ind)
            x=a.read(ind);y=b.read(ind)
            s=attrs.setdefault(label,dict(values=0,different=0,bit_difference=0,max_abs_delta=0.))
            s['values']+=int(x.size)
            s['different']+=int(np.count_nonzero(x!=y))
            typ='u'+str(x.itemsize)
            s['bit_difference']+=int(np.count_nonzero(x.view(typ)!=y.view(typ)))
            if (x!=y).any():s['max_abs_delta']=max(s['max_abs_delta'],float(np.max(np.abs(x.astype('d')-y))))
    assert len(used)==len(a.doc['accessors'])
    for img in a.doc['images']:
        v=a.doc['bufferViews'][img['bufferView']]
        offset=v['byteOffset'];end=offset+v['byteLength']
        assert a.buf[a.o+offset:a.o+end]==b.buf[b.o+offset:b.o+end]
    assert attrs['POSITION']['bit_difference']==attrs['indices']['bit_difference']==0
    assert attrs['NORMAL']['max_abs_delta']<1e-6 and attrs['TEXCOORD_0']['max_abs_delta']<1e-6
    return attrs
if __name__=='__main__':print(json.dumps(attributes(*sys.argv[1:]),indent=2))
