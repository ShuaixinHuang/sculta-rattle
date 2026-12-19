"""Exercise the distributed page with networking disabled."""
from pathlib import Path
import sys
import struct
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from playwright.sync_api import sync_playwright

with TemporaryDirectory() as tmp, sync_playwright() as pw:
    with ZipFile(sys.argv[1] if len(sys.argv)>1 else 'build/Sculta-Studio.zip') as archive:
        assert archive.testzip() is None
        archive.extractall(tmp)
    browser = pw.chromium.launch()
    page = browser.new_page(offline=True)
    errors = []
    page.on('pageerror', lambda exc: (print(exc, flush=True), errors.append(str(exc))))
    page.goto((Path(tmp)/'index.html').as_uri())
    page.set_default_timeout(5000)
    field = page.locator('input').first
    field.fill('0')
    assert page.is_disabled('#save')
    assert page.is_disabled('#stl')
    field.fill('12')
    assert page.evaluate("obj.startsWith('v -6 ')")
    page.click('#reset')
    page.click('#lang')
    assert page.locator('#lang').inner_text() == '中文'
    page.click('#wire')
    page.press('#scene', 'ArrowLeft')
    page.click('#plus')
    assert page.evaluate('zoom>1')
    page.click('#minus')
    page.click('#home')
    models = page.locator('option').evaluate_all('opts=>opts.map(o=>o.value)')
    assert len(models) == 11
    for name in models:
        print("Testing", name, flush=True)
        # Space out downloads to avoid Chromium throttling rapid batches.
        page.wait_for_timeout(350)
        page.select_option('#model', name)
        with page.expect_download() as event:
            page.click('#save')
        data = event.value.path().read_bytes()
        assert event.value.suggested_filename == name+'.obj'
        if name in ('box','frustum'):
            assert data == Path('examples',name+'.obj').read_bytes(), name
        else:
            assert b'mtl' not in data and data.count(b'\nf ') > 1000
        with page.expect_download() as event:
            page.click('#stl')
        stl = event.value.path().read_bytes()
        assert event.value.suggested_filename == name+'.stl'
        count = struct.unpack_from('<I', stl, 80)[0]
        assert count == 2 * data.count(b'\nf ')
        assert len(stl) == 84 + count*50
    page.set_viewport_size({'width':375,'height':800})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    if (Path(tmp)/'large.html').exists():
        # Check source builds and the published viewer.
        page.goto((Path(tmp)/'large.html').as_uri())
        page.set_default_timeout(30000)
        def upload(name, payload, expected):
            page.set_input_files('#pick', dict(name=name, mimeType='application/octet-stream', buffer=payload))
            page.wait_for_function("s => document.querySelector('#info').textContent.includes(s)", arg=expected)
        upload('quad.obj', b'v 0 0 0\nv 2 0 0\nv 2 2 0\nv 0 2 0\nf -4/1 -3/2 -2/3 -1/4', '2 三角面')
        assert page.evaluate("""() => {
            draw();
            return new Promise(resolve => requestAnimationFrame(() => {
                const pixel = new Uint8Array(4);
                gl.readPixels(canvas.width>>1,canvas.height>>1,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
                resolve(pixel[3] > 0);
            }));
        }""")
        page.select_option('#preset', 'top')
        page.click('#plus')
        page.evaluate("""() => {
            const c=document.querySelector('canvas');
            const ev=(pointerId,clientX)=>({pointerId,clientX,clientY:70});
            fingers.set(1,[20,70]);fingers.set(2,[80,70]);
            c.onpointermove(ev(2,110));
            c.onpointerup(ev(1,20));c.onpointerup(ev(2,110));
        }""")
        assert page.evaluate('zoom>1.8 && panX>0 && fingers.size===0')
        page.click('#fit')
        assert page.evaluate('zoom===1 && panX===0')
        with page.expect_download() as png:
            page.click('#png')
        assert png.value.path().read_bytes().startswith(bytes.fromhex('89504e470d0a1a0a'))
        with page.expect_download() as download:
            page.click('#export')
        mesh = download.value.path().read_bytes()
        assert len(mesh)==184 and struct.unpack_from('<I',mesh,80)==(2,)
        assert struct.unpack_from('<12f',mesh,84)==(0,0,1,0,0,0,2,0,0,2,2,0)
        upload('bad.obj', b'v 0 0 0\nf 1 2 3', '索引')
        upload('bad.stl', bytes(80), '不完整')
        tri = struct.pack('<12fH', 0,0,1, 0,0,0, 1,0,0, 0,1,0, 0)
        upload('mesh.stl', bytes(80)+struct.pack('<I', 33000)+tri*33000, '33,000 三角面')
        assert page.evaluate('parts.length') == 2
        with page.expect_download() as blocks:
            page.click('#export')
        assert blocks.value.path().read_bytes()==bytes(80)+struct.pack('<I',33000)+tri*33000
        upload('mesh.obj', b'v 0 0 0\nv 1 0 0\nv 0 1 0\n'+b'f 1 2 3\n'*140000, '140,000 三角面')
        assert page.evaluate('parts.length') == 5
        page.click('#fit')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        print('Offline large mesh checks passed')
    assert not errors, errors
    browser.close()
print('All 11 offline downloads passed.')
