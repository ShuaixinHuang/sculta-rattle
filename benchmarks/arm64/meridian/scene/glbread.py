# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np,json,struct
from pathlib import Path
class GLB:
    def __init__(self,file):
        self.buf=Path(file).read_bytes()
        sig,ver,size,l,kind=struct.unpack_from('<4sIIII',self.buf,0)
        assert sig==b'glTF' and ver==2 and size==len(self.buf) and kind==0x4e4f534a
        self.o=28+l
        self.doc=json.loads(self.buf[20:20+l].decode())
        assert struct.unpack_from('<II',self.buf,20+l)==(len(self.buf)-self.o,0x4e4942)
    def read(self,k):
        v=self.doc['accessors'][k]
        w={'SCALAR':1,'VEC3':3,'VEC2':2}[v['type']]
        view=self.doc['bufferViews'][v['bufferView']]
        typ={5126:'<f4',5123:'<u2',5125:'<u4'}[v['componentType']]
        off=self.o+view['byteOffset']
        assert off%4==0 and off+view['byteLength']<=len(self.buf)
        a=np.frombuffer(self.buf,dtype=typ,count=w*v['count'],offset=off)
        assert a.nbytes==view['byteLength']
        return a.reshape((-1,w))
    def instances(self,internal=True):
        def visit(idx,mat,parent):
            node=self.doc['nodes'][idx]
            if 'matrix' in node and not (internal and idx==0):mat=mat@np.array(node['matrix']).reshape(4,4).T
            if 'mesh' in node:
                mesh=self.doc['meshes'][node['mesh']]
                prim=mesh['primitives'][0]
                material=self.doc['materials'][prim['material']]['name']
                yield parent,node['name'],material,mat,prim,mesh['extras']['part']
            for k in node.get('children',[]):yield from visit(k,mat,node['name'])
        yield from visit(0,np.eye(4),'')
