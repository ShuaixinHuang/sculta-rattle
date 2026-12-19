"""Package the six display poses and a closed hand for OBJ viewers."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from check import validate
from models import models
from motion import pose

root = Path('build')
with ZipFile(root/'Sculta-Gear.zip', 'w', ZIP_DEFLATED) as archive:
    for i,(vertices,_,name) in enumerate(models):
        archive.write(root/f'{name}.mtl',f'{name}.mtl')
        source = (root/f'{name}.obj').read_text().splitlines()
        for label, t in ([('Grip-Open',0),('Grip-Fist',.5)] if i==3 else [(name,.5)]):
            points = iter((pose(vertices,i,i,t) + [0,0,4.6]).reshape(-1,3))
            lines = ['v ' + ' '.join(map(str,next(points))) if line.startswith('v ') else line
                     for line in source]
            path = root/f'{label}-posed.obj'
            path.write_text('\n'.join(lines)+'\n')
            assert validate(path)==len(vertices)
            archive.write(path,f'{label}.obj')
print('Seven posed OBJ files and six material libraries validated.')
