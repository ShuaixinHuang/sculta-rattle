# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np
def read_obj(path):
    data=path.read_bytes()
    raw,body=data.split(b'g ',1)
    v=np.fromstring(raw.replace(b'v ',b''),sep=' ',dtype=np.float64).reshape((-1,3))
    chunks=[]
    for buf in body.split(b'\ng '):
        name,faces=buf.split(b'\n',1)
        width=faces.split(b'\n',1)[0].count(b' ')
        if width not in (3,4):raise ValueError((path,name,faces[:60]))
        f=np.fromstring(faces.replace(b'f ',b''),sep=' ',dtype=np.int32).reshape((-1,width))-1
        assert f.max()<len(v) and f.min()>=0
        chunks.append((name.decode('ascii'),f))
    assert np.isfinite(v).all()
    return v,chunks
def unit(a):
    d=np.sqrt(np.einsum('ij,ij->i',a,a))
    if d.min()<=1e-16:raise ValueError('degenerate face or normal')
    return a/d[:,None]
def triangles(f):
    if f.shape[1]==3: return f
    out=np.empty((len(f)*2,3),dtype='i4')
    out[0::2]=f[:,0:3]
    out[1::2,0]=f[:,0]
    out[1::2,1:3]=f[:,2:4]
    return out
def render_mesh(v,chunks,flat):
    # Split only original OBJ smoothing boundaries. Average unit polygon
    # normals instead of averaging diagonal splits on thin curved strips.
    positions=[];normals=[];faces=[];cursor=0
    for name,f in chunks:
        a,b,c=[v[f[:,k]] for k in range(3)]
        normal=np.cross(b-a,c-a)
        if f.shape[1]==4: normal+=np.cross(c-a,v[f[:,3]]-a)
        normal=unit(normal)
        if flat:
            p=v[f.ravel()]
            n=np.repeat(normal,f.shape[1],axis=0)
            ind=np.arange(f.size,dtype=np.int32).reshape(f.shape)
        else:
            lo=int(f.min()); hi=int(f.max()+1)
            p=v[lo:hi]
            ind=f-lo
            used=np.bincount(ind.ravel(),minlength=len(p))>0
            if not used.all():
                p=p[used];ind=(np.cumsum(used,dtype=np.int32)-1)[ind]
            n=np.empty_like(p)
            for i in range(3):
                n[:,i]=sum(np.bincount(col,weights=normal[:,i],minlength=len(p)) for col in ind.T)
            n=unit(n)
        positions.append(p.astype('f'));normals.append(n.astype('f'))
        faces.append(triangles(ind)+cursor);cursor+=len(p)
    return np.vstack(positions),np.vstack(normals),np.vstack(faces)
