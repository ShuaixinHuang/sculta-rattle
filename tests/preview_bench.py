"""Time CPU four-view PNG generation, excluding model I/O and MCP overhead."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import numpy as np
from mesh_ops import render_views

import time
def bench(fn,p,f):
    t=time.perf_counter()
    data=fn(p,f,192)
    print(len(f),round(time.perf_counter()-t,3))
    assert data.startswith(bytes.fromhex("89504e470d0a1a0a"))
def grid(n):
    v,u=np.mgrid[0:n+1,0:n+1]/n
    p=np.stack([u,v,.2*np.sin(10*u)*np.cos(8*v)],axis=-1).reshape(-1,3)
    ids=np.arange(len(p)).reshape(n+1,n+1)[:-1,:-1].reshape(-1,1)
    return p,np.vstack([ids+[0,1,n+1],ids+[1,n+2,n+1]])


if __name__ == "__main__":
    print("triangles seconds (192 px per view)")
    for n in (150,500):
        bench(render_views,*grid(n))
