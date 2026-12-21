# SPDX-License-Identifier: GPL-3.0-or-later
"""The batch runner executes the installed production commands and isolated add-ons."""
from pathlib import Path
import argparse, hashlib, json, os, shutil, subprocess, time, random, sys
from watch import build
HERE=Path(__file__).resolve().parents[1]
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def executables(kind):
    installed='sculta-rattle-native' if kind=='rattle' else 'sculta-rattle'
    candidate=HERE/'bin'/installed
    p=os.getenv('MERIDIAN_'+kind.upper(),str(candidate) if candidate.exists() else shutil.which(installed))
    if not p: raise SystemExit('Cannot find '+installed)
    return {'sculta':Path(p).resolve(),'profiles':HERE/'bin'/('meridian-'+kind)}
def emit(plan,kind,into,seed=0):
    into=Path(into).resolve();into.mkdir(parents=True,exist_ok=True)
    exe=executables(kind)
    seq=list(range(len(plan['commands'])))
    if seed:random.Random(seed).shuffle(seq)
    if any(into.glob('*.obj')):raise FileExistsError('Choose an empty mesh directory')
    script=[]
    for i in seq:
        cmd=plan['commands'][i]
        argv=[str(into/f'{i:04d}.obj'),str(exe[cmd['tool']]),*cmd['args']]
        if any('\t' in a or '\n' in a for a in argv):raise ValueError('path has line separator')
        script.append('\t'.join(argv)+'\n')
    req=''.join(script).encode()
    start=time.monotonic_ns()
    out=subprocess.run([HERE/'bin/batch'],input=req,stdout=subprocess.PIPE,check=True,timeout=500)
    elapsed=time.monotonic_ns()-start
    raw=[[int(f) for f in ln.split()] for ln in out.stdout.splitlines()]
    assert len(raw)==len(seq)
    stats=[None]*len(seq)
    for i,row in zip(seq,raw):
        stats[i]=row
    data={'engine':kind,'level':plan['quality'],'seed':seed,
          'sha256':{k:sha(p) for k,p in exe.items()},'batch_wall_ns':elapsed,'sequence':seq,
          'columns':['wall_ns','user_us','system_us','maxrss_KiB','bytes'],'rows':stats}
    for t in ['total','sculta','profiles']:
        rows=[v for op,v in zip(plan['commands'],stats) if t=='total' or op['tool']==t]
        data[t]={'commands':len(rows),'wall_ms':sum(x[0] for x in rows)/1e6,'cpu_ms':sum(x[1]+x[2] for x in rows)/1e3,
                 'peak_kib':max(x[3] for x in rows),'bytes':sum(x[4] for x in rows)}
    (into/'measurement.json').write_text(json.dumps(data,indent=1))
    print(kind,plan['quality'],'parts',len(seq), 'sum_ms',round(data['total']['wall_ms'],3),
          'batch_ms',round(elapsed/1e6,3),'MiB',round(data['total']['bytes']/2**20,3),
          'KiB',data['total']['peak_kib'],flush=True)
    return data
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('kind',choices=['rust','rattle'])
    ap.add_argument('level',choices=['fit','travel','high','stress'])
    ap.add_argument('dest',type=Path)
    ap.add_argument('--cpu',type=int)
    ap.add_argument('--seed',type=int,default=0)
    a=ap.parse_args()
    if a.cpu is not None:os.sched_setaffinity(0,{a.cpu})
    spec=build(a.level)
    emit(spec,a.kind,a.dest,a.seed)
    (a.dest/'plan.json').write_text(json.dumps(spec,indent=1))
