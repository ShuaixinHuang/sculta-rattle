# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble each CLI's own positions and topology in metres with local pivots."""
import os,sys,json,struct,math,hashlib,zlib,argparse,resource,time
from pathlib import Path
import numpy as np
from mesh import read_obj,render_mesh
def lin(hexcolor):
    c=np.array(bytes_to_rgb(hexcolor))/255.
    return np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4).tolist()
def bytes_to_rgb(col):return list(bytes.fromhex(col))
def grain():
    # Tiny brushed finish. All colour channels and positions remain independent of it.
    rng=np.random.default_rng(7051);size=256
    a=rng.normal(0,16,(size,1))+rng.normal(0,4,(size,size))
    pix=np.full((size,size,3),255,np.uint8)
    pix[:,:,1]=np.clip(209+a,142,255).astype('u1')
    def be(a):return struct.pack('>I',a)
    def chunk(tag,p):return be(len(p))+tag+p+be(zlib.crc32(tag+p))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',be(size)*2+bytes([8,2,0,0,0]))+
            chunk(b'IDAT',zlib.compress(b''.join(b'\0'+r.tobytes() for r in pix)))+chunk(b'IEND',b''))
def matrix(R,T):
    m=np.eye(4);m[:3,:3]=R;m[:3,3]=np.asarray(T)*.001
    return m.T.flatten().tolist()

def pack(folder,out):
    then=time.monotonic()
    folder=Path(folder);out=Path(out)
    plan=json.loads((folder/'plan.json').read_text())
    batch=json.loads((folder/'measurement.json').read_text())
    mat=[];nodes=[];meshes=[];views=[];acc=[];allmat={};baseg={};gids={}
    binary=bytearray()
    def buf(data,target=0):
        while len(binary)%4:binary.append(0)
        view={'buffer':0,'byteOffset':len(binary),'byteLength':len(data)}
        if target:view['target']=target
        binary.extend(data);views.append(view)
        return len(views)-1
    def addvec(arr,attr=False):
        count=len(arr);width=1 if arr.ndim==1 else arr.shape[1]
        view=buf(arr.tobytes(),34962 if width>1 else 34963)
        v={'bufferView':view,'componentType':{np.dtype('float32'):5126,np.dtype('uint32'):5125,np.dtype('uint16'):5123}[arr.dtype],
           'count':count,'type':{1:'SCALAR',2:'VEC2',3:'VEC3'}[width]}
        if attr:v.update(min=arr.min(0).tolist(),max=arr.max(0).tolist())
        acc.append(v);return len(acc)-1
    rough=buf(grain())
    for name,(color,metal,r) in plan['materials'].items():
        allmat[name]=len(mat)
        brush=name in ('satin','palladium','ash','slate','brass','graphite')
        base={'baseColorFactor':[*lin(color),.064 if name=='glass' else 1.0],
              'metallicFactor':metal,'roughnessFactor':min(1.,r*(1.22 if brush else 1.))}
        doc={'name':name,'pbrMetallicRoughness':base}
        if brush:base['metallicRoughnessTexture']={'index':0}
        if name=='glass':doc.update(alphaMode='BLEND')
        if name=='lume':doc['emissiveFactor']=[.08,.075,.051]
        mat.append(doc)
    root={'name':'MERIDIAN 01','children':[], 'matrix':matrix([[1.,0,0],[0,0,1],[0,-1,0]],[0,0,0])}
    nodes.append(root)
    for g,spec in plan['groups'].items():
        parent=spec['parent']
        idx=len(nodes);gids[g]=idx
        nd={'name':g,'children':[]}
        if spec['R']!=np.eye(3).tolist() or any(spec['T']):
            nd['matrix']=matrix(spec['R'],spec['T'])
        nodes.append(nd)
        nodes[gids[parent] if parent else 0]['children'].append(idx)
    bs={};tri=[];sizes=[];mesh_digest=hashlib.sha256()
    useduv={i for g,i,m,*r in plan['instances'] if 'metallicRoughnessTexture' in mat[allmat[m]]['pbrMetallicRoughness']}
    for i,cmd in enumerate(plan['commands']):
        v,groups=read_obj(folder/f'{i:04d}.obj')
        p,n,idx=render_mesh(v,groups,cmd['flat'])
        assert np.isfinite(p).all() and np.isfinite(n).all()
        # Object-space XY and a small depth contribution so edge flats have grain.
        pos=addvec(p*np.float32(.001),True)
        nor=addvec(n)
        uv=addvec(((p[:,:2]+p[:,2,None]*np.array([.43,.68]))*.251).astype('f')) if i in useduv else None
        inds=addvec(idx.astype('<u2' if len(p)<65535 else '<u4').reshape(-1))
        baseg[i]=(pos,nor,inds,uv)
        mesh_digest.update((p*np.float32(.001)).tobytes())
        mesh_digest.update(idx.tobytes())
        tri.append(len(idx));sizes.append(len(v))
    for g,i,m,p,r,name in plan['instances']:
        if (i,m) not in bs:
            bs[i,m]=len(meshes)
            pos,nor,indices,uv=baseg[i]
            at={'POSITION':pos,'NORMAL':nor}
            if 'metallicRoughnessTexture' in mat[allmat[m]]['pbrMetallicRoughness']:at['TEXCOORD_0']=uv
            meshes.append({'name':name+' · '+m,'primitives':[{'attributes':at,'indices':indices,'material':allmat[m]}],
                           'extras':{'part':i,'operation':plan['commands'][i]['args'][0]}})
        nodes[gids[g]]['children'].append(len(nodes))
        part={'name':f'{name} {len(nodes):04d}','mesh':bs[i,m]}
        if any(p) or r!=np.eye(3).tolist():part['matrix']=matrix(r,p)
        nodes.append(part)
    out.parent.mkdir(exist_ok=True,parents=True)
    metrics={'instances':len(plan['instances']),'groups':len(gids),'definitions':len(tri),
             'obj_positions':sum(sizes),'unique_triangles':sum(tri),
             'triangles_drawn':sum(tri[i] for g,i,*_ in plan['instances']),
             'geometry_sha256':mesh_digest.hexdigest()}
    doc={'asset':{'version':'2.0','generator':'Meridian 01 · Sculta Rattle / '+batch['engine']},
         'scene':0,'scenes':[{'name':'Meridian · '+batch['engine'],'nodes':[0]}],
         'nodes':nodes,'meshes':meshes,'materials':mat,'accessors':acc,'bufferViews':views,
         'buffers':[{'byteLength':len(binary)}],'images':[{'name':'satin','mimeType':'image/png','bufferView':rough}],
         'textures':[{'source':0}],
         'extras':{'units':'metres','clock':plan['time'],'quality':plan['quality'],'engines':batch['sha256'],
                    'gear_train':plan['gear_train'],**metrics}}
    text=json.dumps(doc,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
    text+=b' '*(-len(text)%4)
    binary+=bytes(-len(binary)%4)
    with out.open('wb') as f:
        f.write(struct.pack('<4sIIII',b'glTF',2,28+len(text)+len(binary),len(text),0x4e4f534a))
        f.write(text)
        f.write(struct.pack('<II',len(binary),0x004e4942));f.write(binary)
    metrics.update(output_bytes=out.stat().st_size,pack_ms=1000*(time.monotonic()-then),
                   pack_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    (folder/'pack.json').write_text(json.dumps(metrics,indent=2))
    print(out.name,metrics,flush=True)
    return metrics
if __name__=='__main__':
    pack(*sys.argv[1:])
