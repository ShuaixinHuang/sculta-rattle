#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run all geometry operations from scratch. Alternate the first engine in balanced pairs."""
import argparse,datetime,json,os,platform,resource,subprocess,sys,time,shutil,statistics,tempfile
from pathlib import Path
for x in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','OMP_NUM_THREADS'):os.environ[x]='1'
import numpy as np
from emit import emit,sha,executables
from watch import build
HERE=Path(__file__).resolve().parent
def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
def timer():return time.perf_counter_ns()
def write(p,d):
    p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
def run(level,kind,seed,path,index,record):
    # The parent stays loaded to alternate runs. Each generator invocation and packer
    # is a fresh process. Packing includes all OBJ parsing, normals, UVs and GLB output.
    start=timer()
    d=build(level)
    post=timer()
    log=emit(d,kind,path,seed)
    (path/'plan.json').write_text(json.dumps(d,indent=1))
    before_export=timer()
    glb=path.with_suffix('.glb')
    subprocess.run([sys.executable,HERE/'pack.py',path,glb],stdout=subprocess.DEVNULL,check=True,timeout=600)
    stop=timer()
    pack=json.loads((path/'pack.json').read_text())
    row=dict(level=level,engine=kind,round=index,seed=seed,
             geometry_ms=log['batch_wall_ns']/1e6,layout_ms=(post-start)/1e6,
             export_ms=(stop-before_export)/1e6,full_ms=(stop-start)/1e6,
             cli_cpu_ms=log['total']['cpu_ms'],max_cli_kib=log['total']['peak_kib'],
             max_pack_kib=pack['pack_peak_kib'],raw_bytes=log['total']['bytes'],
             pack=pack,sculta=log['sculta'],profiles=log['profiles'],binary_sha256=log['sha256'])
    # Integrity checks and removal of temporary outputs are outside both timers.
    row['glb_sha256']=sha(glb)
    write(record,row | {'raw':log})
    print('  pack %.1f ms  all %.1f ms  %d triangles'%(row['export_ms'],row['full_ms'],pack['triangles_drawn']),flush=True)
    return row
def report(data):
    agg={}
    for level in dict.fromkeys(r['level'] for r in data):
        by={}
        for kind in ['rust','rattle']:
            series=[r for r in data if r['level']==level and r['engine']==kind]
            assert len(set(i['glb_sha256'] for i in series))==1
            values={k:[r[k] for r in series] for k in ('geometry_ms','layout_ms','export_ms','full_ms','cli_cpu_ms')}
            values['sculta_ms']=[r['sculta']['wall_ms'] for r in series]
            values['profiles_ms']=[r['profiles']['wall_ms'] for r in series]
            summary={k:{'median':statistics.median(s),'min':min(s),'max':max(s)} for k,s in values.items()}
            for k in ['max_cli_kib','max_pack_kib']:summary[k]=max(r[k] for r in series)
            for k in ['glb_sha256','raw_bytes']:summary[k]=series[0][k]
            by[kind]=summary
        for k in ['geometry_ms','full_ms','cli_cpu_ms','sculta_ms','profiles_ms']:
            by[k+'_speedup']=by['rust'][k]['median']/by['rattle'][k]['median']
        by['case']={k:series[0]['pack'][k] for k in ['definitions','instances','groups','obj_positions','unique_triangles','triangles_drawn','output_bytes']}
        agg[level]=by
    return agg
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('output',type=Path)
    ap.add_argument('--cpu',type=int,default=max(os.sched_getaffinity(0)))
    ap.add_argument('--levels',nargs='+',choices=['travel','high','stress'],default=['travel','high','stress'])
    ap.add_argument('--rounds',type=int,default=4)
    a=ap.parse_args()
    if a.rounds not in [2,4,8] or len(set(a.levels))!=len(a.levels):ap.error('provide 2, 4 or 8 rounds and unique levels')
    os.sched_setaffinity(0,{a.cpu})
    target=a.output.resolve()
    target.mkdir(parents=True,exist_ok=False)
    result=target/'results';result.mkdir()
    models=target/'models';models.mkdir()
    info=dict(start_utc=stamp(),arch=platform.machine(),release=platform.release(),affinity=sorted(os.sched_getaffinity(0)),rounds=a.rounds,
              interpreter=sys.version.split()[0],numpy=np.__version__,levels=a.levels,
              batch_sha256=sha(HERE.parent/'bin/batch'),
              engines={k:{i:sha(path) for i,path in executables(k).items()} for k in ['rust','rattle']})
    freq=Path(f'/sys/devices/system/cpu/cpu{a.cpu}/cpufreq/cpuinfo_max_freq')
    if freq.is_file():info['reported_max_khz']=int(freq.read_text())
    write(result/'settings.json',info)
    runs=[]
    order=('rust','rattle')
    def case(level,kind,work,index,seed):
        base=f'{level}-{kind}'
        row=run(level,kind,seed,work/base,index,result/f'{base}-{index}.json')
        assert row['binary_sha256']==info['engines'][kind]
        if index>0:runs.append(row)
        if index==a.rounds:
            shutil.copyfile(work/base/'plan.json',result/(base+'-plan.json'))
        return row
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        for kind in order:case('travel',kind,Path(tmp),0,2)
    # Rotate workloads between pairs so neither the larger difficulty nor an
    # implementation consistently goes first. Identical shuffle in each pair.
    for j in range(a.rounds):
        for step in range(len(a.levels)):
            n=(j+step)%len(a.levels)
            level=a.levels[n]
            seed=10240+j*19+('travel','high','stress').index(level)
            engines=order if ((j%4 in (0,3)) != bool(n%2)) else order[::-1]
            print('Round',j+1,level,' > '.join(engines),stamp(),flush=True)
            for kind in engines:
                if j+1==a.rounds:
                    case(level,kind,models,j+1,seed)
                else:
                    with tempfile.TemporaryDirectory(dir=target) as tmp:
                        case(level,kind,Path(tmp),j+1,seed)
                write(result/'measurements.json',runs)
    info.update(end_utc=stamp(),measured_runs=len(runs),commands=sum(r['sculta']['commands']+r['profiles']['commands'] for r in runs))
    write(result/'settings.json',info)
    summary=report(runs)
    write(result/'summary.json',summary)
    for lvl,r in summary.items(): print(lvl,'native geometry %.3fx  full %.3fx'%(r['geometry_ms_speedup'],r['full_ms_speedup']))
if __name__=='__main__':main()
