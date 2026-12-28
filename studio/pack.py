"""Build the offline Studio from the validated gear archive."""
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

with ZipFile('build/Sculta-Gear.zip') as gear:
    files = {name: gear.read(name) for name in gear.namelist()}
# The viewer splits records and removes material directives on LF boundaries.
# Normalize embedded samples from Windows builds, keeping the originals intact.
samples = {Path(k).stem: v.decode().replace('\r\n', '\n')
           for k, v in files.items() if k.endswith('.obj')}
if len(samples) != 9:
    raise ValueError('Expected nine poses')
html = Path('studio/index.html').read_text(encoding='utf8')
marker = 'const samples={};'
if html.count(marker) != 1:
    raise ValueError('Missing sample placeholder')
data = json.dumps(samples).replace('<', r'\u003c')
html = html.replace(marker, 'const samples=' + data + ';')
for shape in ('box', 'frustum'):
    files[shape+'.obj'] = Path('examples', shape+'.obj').read_bytes()
with ZipFile('build/Sculta-Studio.zip', 'w') as out:
    out.writestr(ZipInfo('index.html'), html, ZIP_DEFLATED)
    for asset in ('large.html', 'director.css', 'director.js'):
        out.writestr(ZipInfo(asset), (Path('studio') / asset).read_bytes(), ZIP_DEFLATED)
    out.writestr(ZipInfo('LICENSE'), Path('LICENSE').read_bytes(), ZIP_DEFLATED)
    for name, content in sorted(files.items()):
        out.writestr(ZipInfo('models/'+name), content, ZIP_DEFLATED)
print('Open index.html after extracting build/Sculta-Studio.zip')
