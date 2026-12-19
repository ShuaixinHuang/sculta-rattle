"""Package the six designs and four hand poses for OBJ viewers."""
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
        for label, shot, t in ([("Grip-Open",3,0), ("Grip-Fist",3,.5),
                                ("Grip-Pinch",1,.55), ("Grip-Release",1,.65)]
                               if i==3 else [(name,i,.5)]):
            points = iter((pose(vertices,i,shot,t) + [0,0,4.6]).reshape(-1,3))
            lines = ['v ' + ' '.join(map(str,next(points))) if line.startswith('v ') else line
                     for line in source]
            path = root/f'{label}-posed.obj'
            path.write_text('\n'.join(lines)+'\n')
            assert validate(path)==len(vertices)
            archive.write(path,f'{label}.obj')
print('Nine posed OBJ files and six material libraries validated.')
