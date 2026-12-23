#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the trig decomposition using corresponding model outputs and invocation records."""
import json,sys
from pathlib import Path
from mesh import read_obj
from attributes import attributes
import numpy as np
from emit import sha
def compare(basedir,newdir,level):
    base=Path(basedir);new=Path(newdir)
    out={}
    def load(p):return json.loads(p.read_text())
    for kind in ['rust','rattle']:
        key=level+'-'+kind
        a=base/'models'/key;b=new/'models'/key
        plan=load(a/'plan.json')
        assert plan==load(b/'plan.json')
        assert load(a/'measurement.json')['sha256']['sculta']==load(b/'measurement.json')['sha256']['sculta']
        rounds=load(base/'results/settings.json')['rounds']
        for i in range(1,rounds+1):
            trace=key+f'-{i}.json'
            assert load(base/'results'/trace)['raw']['sequence']==load(new/'results'/trace)['raw']['sequence']
        changed=0;od=0;loops=0;vertices=0
        for i,op in enumerate(plan['commands']):
            file=f'{i:04d}.obj'
            if op['args'][0]!='rose':
                # The remaining operations must not change as a side effect.
                assert sha(a/file)==sha(b/file),file
                continue
            v,c=read_obj(a/file);z,d=read_obj(b/file)
            assert len(c)==len(d)
            for (n,x),(m,y) in zip(c,d):assert n==m and np.array_equal(x,y)
            od=max(od,float(np.max(np.abs(v-z))))
            changed+=int(np.sum(v!=z))
            loops+=1
            vertices+=len(v)
        assert od<=1e-10
        out[kind]=dict(operations=loops,vertices=vertices,unequal_raw_coords=changed,max_raw_delta_mm=od,other_identical_obj=len(plan['commands'])-loops,
                      attributes=attributes(str(a)+'.glb',str(b)+'.glb'))
    return out
if __name__=='__main__':print(json.dumps(compare(*sys.argv[1:]),indent=2))
