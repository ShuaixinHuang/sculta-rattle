#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Postprocess recorded measurements with no additional executions."""
import json,sys
from pathlib import Path
from statistics import median
from collections import defaultdict
def read(name):return json.loads(name.read_text())
def process(r):
    out={}
    manifest=read(r/'settings.json')
    records=read(r/'measurements.json')
    for lvl in manifest['levels']:
        plan=read(r/f'{lvl}-rust-plan.json')
        assert plan==read(r/f'{lvl}-rattle-plan.json')
        table=defaultdict(list)
        for i,op in enumerate(plan['commands']):table[op['args'][0]].append(i)
        series={k:[read(r/f'{lvl}-{k}-{i+1}.json')['raw'] for i in range(manifest['rounds'])] for k in ['rust','rattle']}
        for a,b in zip(*series.values()):assert a['sequence']==b['sequence']
        def won(key):
            rid=lambda kind:[x[key] for x in records if x['level']==lvl and x['engine']==kind]
            return sum(a>b for a,b in zip(rid('rust'),rid('rattle')))
        info=dict(rattle_geometry_wins=won('geometry_ms'),rattle_full_wins=won('full_ms'),op={})
        for name,ids in table.items():
            ops={'commands':len(ids),'executable':plan['commands'][ids[0]]['tool']}
            for engine,runs in series.items():
                wall=[sum(raw['rows'][i][0] for i in ids)/1e6 for raw in runs]
                cpu=[sum(sum(raw['rows'][i][1:3]) for i in ids)/1e3 for raw in runs]
                ops[engine]={'wall_ms':median(wall),'cpu_ms':median(cpu),'bytes':sum(runs[0]['rows'][i][-1] for i in ids)}
            ops['saved_wall_ms']=ops['rust']['wall_ms']-ops['rattle']['wall_ms']
            ops['saved_cpu_ms']=ops['rust']['cpu_ms']-ops['rattle']['cpu_ms']
            info['op'][name]=ops
        out[lvl]=info
    (r/'operations.json').write_text(json.dumps(out,indent=2)+'\n')
    return out
if __name__=='__main__':
    for k,row in process(Path(sys.argv[1])).items():
        print(k,'native geometry/full wins',row['rattle_geometry_wins'],row['rattle_full_wins'])
        for op,m in sorted(row['op'].items(),key=lambda p:-p[1]['rust']['wall_ms']):
            print(f"{op:10} {m['rust']['wall_ms']:8.3f} {m['rattle']['wall_ms']:8.3f} {m['saved_wall_ms']:+8.3f} {m['saved_cpu_ms']:+8.3f}")
