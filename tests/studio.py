"""Exercise the distributed page with networking disabled."""
from pathlib import Path
import time
import base64
import json
import sys
import struct
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from playwright.sync_api import sync_playwright

# Chinese viewer status text must also be printable on Windows CI.
sys.stdout.reconfigure(errors="backslashreplace")
ROOT = Path(__file__).resolve().parents[1]


def check_gltf_strips_and_fans(upload, convert):
    a, b, c, d, center = (0,0,0), (2,0,0), (0,2,0), (2,2,0), (1,1,0)

    def model(mode, vertices, indices=None, *, mirror=False):
        data = b''.join(struct.pack('<3f', *v) for v in vertices)
        primitive = dict(mode=mode, attributes=dict(POSITION=0))
        views = [dict(buffer=0, byteLength=len(data))]
        accessors = [dict(bufferView=0, componentType=5126, type='VEC3', count=len(vertices),
                          min=[0,0,0], max=[2,2,0])]
        if indices is not None:
            primitive['indices'] = 1
            views.append(dict(buffer=0, byteOffset=len(data), byteLength=len(indices)))
            accessors.append(dict(bufferView=1, componentType=5121, type='SCALAR', count=len(indices)))
            data += indices
        buffer = dict(byteLength=len(data))
        doc = dict(asset=dict(version='2.0'), buffers=[buffer], bufferViews=views, accessors=accessors,
                   meshes=[dict(primitives=[primitive])], scenes=[dict(nodes=[0])], scene=0,
                   nodes=[dict(mesh=0, scale=[-1 if mirror else 1, 1, 1])])
        if indices is None:
            buffer['uri'] = 'data:application/octet-stream;base64,' + base64.b64encode(data).decode()
            return json.dumps(doc).encode()
        header = json.dumps(doc).encode()
        header += b' ' * (-len(header) % 4)
        data += bytes(-len(data) % 4)
        return (struct.pack('<4s4I', b'glTF', 2, 28+len(header)+len(data), len(header), 0x4e4f534a)
                + header + struct.pack('<II', len(data), 0x004e4942) + data)

    def check_faces(stl, faces):
        assert struct.unpack_from('<I', stl, 80) == (len(faces),)
        for i, (u, v, w) in enumerate(faces):
            assert struct.unpack_from('<12f', stl, 84+50*i) == (0,0,1, *u, *v, *w), i

    upload('strip.gltf', model(5, [a,b,c,d]), 'strip.gltf · 2 三角面')
    check_faces(convert('stl'), [(a,b,c), (b,d,c)])
    upload('mirror.glb', model(5, [d,c,b,a], bytes([3,2,1,0]), mirror=True), 'mirror.glb · 2 三角面')
    check_faces(convert('stl'), [(a,c,(-2,0,0)), ((-2,0,0),c,(-2,2,0))])
    upload('fan.gltf', model(6, [a,b,d,c]), 'fan.gltf · 2 三角面')
    check_faces(convert('stl'), [(a,b,d), (a,d,c)])

    # The fan center is index 4, including after the first 32,768 faces are uploaded.
    ring = bytes([4]) + bytes([0,1,3,2])*8192 + bytes([0,1,3])
    vertices = [a,b,c,d,center]
    upload('fan.glb', model(6, vertices, ring), 'fan.glb · 32,770 三角面')
    mesh = convert('stl')
    check_faces(mesh, [(center,a,b), (center,b,d), (center,d,c), (center,c,a)]*8192
                + [(center,a,b), (center,b,d)])
    upload('lines.gltf', model(3, vertices), '仅支持静态 glTF 三角面')
    upload('short.glb', model(5, vertices, bytes([1,2])), 'glTF 三角面不完整')
    upload('incomplete.gltf', model(4, vertices), 'glTF 三角面不完整')
    upload('bad.glb', model(6, vertices, ring[:-1]+bytes([5])), 'glTF 面索引超出范围')
    assert convert('stl') == mesh


def check_distant_fit(page, upload, convert):
    # Each endpoint is exact in float32, but all three midpoints round to
    # one of the ends. Cover both rounding directions and negative positions.
    a = 2**24
    vertices = [(x, y, z) for x in (a, a+2) for y in (-a-2, -a) for z in (a+2, a+4)]
    cube = ''.join(f'v {x} {y} {z}\n' for x, y, z in vertices)
    cube += 'f 1 2 4 3\nf 5 7 8 6\nf 1 5 6 2\nf 3 4 8 7\nf 1 3 7 5\nf 2 6 8 4\n'
    upload('distant.obj', cube.encode(), 'distant.obj · 12 三角面')
    for view in ('top', 'right', 'front', 'iso'):
        w, h, left, right, bottom, top = page.evaluate("""view => {
            fit(view);
            return new Promise(resolve => requestAnimationFrame(() => {
                const w = canvas.width, h = canvas.height, pixels = new Uint8Array(w*h*4);
                gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
                let left = w, right = -1, bottom = h, top = -1;
                for(let y = 0; y < h; y++) for(let x = 0; x < w; x++) {
                    if(!pixels[4*(y*w+x)+3]) continue;
                    left = Math.min(left,x); right = Math.max(right,x);
                    bottom = Math.min(bottom,y); top = Math.max(top,y);
                }
                resolve([w,h,left,right,bottom,top]);
            }));
        }""", view)
        bounds = (view, w, h, left, right, bottom, top)
        assert 0 < left < right < w-1 and 0 < bottom < top < h-1, bounds
        assert abs(left+right+1-w) <= 1 and abs(bottom+top+1-h) <= 1, bounds
    # View centering must never move vertices in the exported file.
    stl = convert('stl')
    assert struct.unpack_from('<I', stl, 80) == (12,)
    triangles = struct.iter_unpack('<12fH', stl[84:])
    assert {face[i:i+3] for face in triangles for i in (3,6,9)} == set(vertices)


with TemporaryDirectory() as tmp, sync_playwright() as pw:
    source = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT / 'build/Sculta-Studio.zip'
    if source.is_dir():
        tmp = source.resolve()
        assert (tmp/'large.html').is_file()
    else:
        with ZipFile(source) as archive:
            assert archive.testzip() is None
            # Desktop installers extract this archive directly. Catch stale viewer assets.
            if source.resolve() == (ROOT / 'downloads/Sculta-Studio.zip').resolve():
                for asset in ('large.html', 'director.js', 'director.css'):
                    shipped = archive.read(asset).decode('utf-8').replace('\r\n', '\n')
                    assert shipped == (ROOT / 'studio' / asset).read_text(encoding='utf-8'), (
                        f'Stale {asset} in downloads/Sculta-Studio.zip. Rebuild with make studio.'
                    )
            archive.extractall(tmp)
    # Hosted macOS and Windows workers may lack a hardware GPU.
    args = ['--use-angle=swiftshader'] if source.is_dir() else []
    browser = pw.chromium.launch(args=args)
    page = browser.new_page(offline=True)
    errors = []
    page.on('pageerror', lambda exc: (print(exc, flush=True), errors.append(str(exc))))
    page.goto((Path(tmp)/'index.html').as_uri())
    page.set_default_timeout(5000)
    def check_wheel():
        # Only the default build includes source changes before the next release.
        if len(sys.argv)>1:
            return
        assert page.evaluate("""() => {
            const initial=zoom;
            const wheel=deltaY=>canvas.dispatchEvent(new WheelEvent('wheel',{deltaX:2,deltaY}));
            wheel(-1);
            if(!(zoom>initial))return false;
            wheel(1);
            wheel(0);
            return Math.abs(zoom-initial)<1e-10;
        }""")
    check_wheel()
    field = page.locator('input').first
    field.fill('0')
    assert page.is_disabled('#save')
    assert page.is_disabled('#stl')
    if len(sys.argv)==1:
        # Rebuilding translated labels must not silently restore valid dimensions.
        page.locator('input').nth(1).fill('37')
        page.click('#lang')
        assert field.input_value() == '0'
        assert page.locator('input').nth(1).input_value() == '37'
        assert page.is_disabled('#save') and page.is_disabled('#stl')
        assert 'dimensions' in page.inner_text('#err')
        page.click('#lang')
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
    # Count only draws during the change handler. A later resize may repaint.
    draws = page.evaluate("""() => {
        const select = document.querySelector('#model');
        const home = [yaw, pitch, zoom], paint = draw, frames = [];
        orbit(.2, .1, 1.25);
        draw = () => { frames.push(polys.length); paint(); };
        try {
            select.value = 'Kite';
            select.dispatchEvent(new Event('change'));
        } finally { draw = paint; }
        return {frames, faces: polys.length, reset: [yaw, pitch, zoom].every((v,i) => v === home[i])};
    }""")
    assert draws['reset'] and draws['frames'] == [draws['faces']], draws
    for name in models:
        print("Testing", name, flush=True)
        # Space out downloads to avoid Chromium throttling rapid batches.
        page.wait_for_timeout(350)
        page.select_option('#model', name)
        # Let slow software renderers present the new preview before starting
        # the separate five-second click and download timeouts.
        page.wait_for_function("""async name => {
            const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
            await frame();
            await frame();
            return document.querySelector('#name').textContent === name.toUpperCase()
                && !document.querySelector('#save').disabled && !document.querySelector('#stl').disabled;
        }""", arg=name, timeout=30000)
        with page.expect_download() as event:
            page.click('#save')
        data = event.value.path().read_bytes()
        assert event.value.suggested_filename == name+'.obj'
        if name in ('box','frustum'):
            assert data == (ROOT/'examples'/(name+'.obj')).read_bytes().replace(b'\r\n',b'\n'), name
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
        assert page.evaluate("!!document.querySelector('#view').getContext('webgl2')"), "WebGL2 unavailable"
        def upload(name, payload, expected, *, chooser=None):
            file = dict(name=name, mimeType='application/octet-stream', buffer=payload)
            if chooser is None:
                page.set_input_files('#pick', file)
            else:
                chooser.set_files(file)
            try:
                page.wait_for_function("s => document.querySelector('#info').textContent.includes(s)", arg=expected)
            except Exception:
                print(name, page.locator('#info').text_content().encode('utf-8'), flush=True)
                raise
        if len(sys.argv)==1:  # Source build, before the packaged viewer is updated.
            # Chromium enables chooser interception asynchronously. Subscribe
            # before moving focus so Enter cannot race the first subscription.
            with page.expect_file_chooser() as picker:
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement.id === 'openModel'")
                assert not picker.is_done(), "Tab should only focus the import button"
                page.keyboard.press("Enter")
            assert picker.value.element.get_attribute("id") == "pick"
            upload('unused.obj', b'v 0 0 0\nv 2 0 0\nv 0 3 0\nv 999 999 999\nf 1 2 3',
                   'unused.obj · 1 三角面 · 2 × 3 × 0', chooser=picker.value)
            assert page.evaluate("scene.center.join(',') === '1,1.5,0'")
            assert page.is_enabled('#export')
        upload('quad.obj', b'# square\nv 0 0 0\nv 2 0 0\nv 2 2 0\nv 0 2 0\n'
               b'f -4/1 -3/2 -2/3 -1/4 # ignored / 99', '2 三角面')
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
        check_wheel()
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
        def convert(fmt):
            # Pace consecutive downloads separately from the renderer.
            time.sleep(.25)
            print("Export", fmt, page.inner_text('#info'), flush=True)
            page.select_option('#format', fmt)
            with page.expect_download() as result:
                page.click('#export')
                page.wait_for_function("!document.querySelector('#export').disabled")
                print("Export status", page.inner_text('#info'), flush=True)
            assert result.value.suggested_filename.endswith('.'+('ply' if fmt == 'bply' else fmt))
            return result.value.path().read_bytes()

        for fmt in ('ply','off','obj','glb','gltf'):
            payload = convert(fmt)
            upload('roundtrip.'+fmt, payload, 'roundtrip.'+fmt+' · 2 三角面')
            assert convert('stl') == mesh
        doc = json.loads(payload)
        assert doc['accessors'][0]['max'] == [2,2,0]
        assert doc['accessors'][0]['count'] == 6
        if len(sys.argv)==1:  # Exercise the source build, not the published ZIP.
            # The embedded glTF already carries a data URI, so GLB needs only JSON.
            padded = payload + b' ' * (-len(payload) % 4)
            header = struct.pack('<4s4I', b'glTF', 2, 20+len(padded), len(padded), 0x4e4f534a)
            upload('embedded.glb', header+padded, 'embedded.glb · 2 三角面')
            assert convert('stl') == mesh
            upload('truncated.glb', header+padded[:-4], 'GLB 文件头无效')
        # Interleaved positions, indexed triangles, nested quarter-turn and mirror.
        data = struct.pack('<12f3H', 0,0,0,8, 1,0,0,8, 0,1,0,8, 0,1,2)
        doc['buffers'] = [dict(byteLength=len(data), uri='data:application/octet-stream;base64,'+
                               base64.b64encode(data).decode())]
        doc['bufferViews'] = [dict(buffer=0, byteLength=48, byteStride=16),
                              dict(buffer=0, byteOffset=48, byteLength=6)]
        doc['accessors'] = [dict(bufferView=0, componentType=5126, type='VEC3', count=3,
                                 min=[0,0,0], max=[1,1,0]),
                            dict(bufferView=1, componentType=5123, type='SCALAR', count=3)]
        doc['meshes'][0]['primitives'][0]['indices'] = 1
        doc['nodes'] = [dict(children=[1], translation=[3,4,0],
                             rotation=[0,0,2**-.5,2**-.5]), dict(mesh=0, scale=[-2,1,1])]
        upload('nested.gltf', json.dumps(doc).encode(), 'nested.gltf · 1 三角面')
        assert struct.unpack_from('<12f',convert('stl'),84) == (0,0,1,3,4,0,2,4,0,3,2,0)
        doc['accessors'][1]['count'] = 6
        upload('short.gltf', json.dumps(doc).encode(), '布局无效')
        doc['buffers'][0]['uri'] = 'external.bin'
        upload('external.gltf', json.dumps(doc).encode(), '内嵌数据')
        upload('bad.glb', bytes(28), 'GLB 文件头无效')
        upload('colored.ply', b'ply\nformat ascii 1.0\nelement vertex 4\nproperty uchar red\n'
               b'property float z\nproperty float x\nproperty float y\nelement face 1\n'
               b'property list uchar int vertex_indices\nend_header\n255 0 0 0\n255 0 2 0\n'
               b'255 0 2 2\n255 0 0 2\n4 0 1 2 3', 'colored.ply · 2 三角面')
        assert convert('stl') == mesh
        upload('invalid.off', b'OFF\n3 1 0\n0 0 0\n1 0 0\n0 1 0\n3 0 1 3', '索引')
        upload('short.off', b'OFF 3 1 0\n0 0 0', '网格数据不完整')
        upload('binary.ply', b'ply\nformat binary_little_endian 1.0\n', 'PLY 文件头不完整')
        header = (b'ply\r\nformat binary_big_endian 1.0\r\nelement vertex 4\n'
                  b'property uchar red\nproperty double z\nproperty float32 x\nproperty float32 y\n'
                  b'element face 1\nproperty list uchar ushort vertex_indices\nend_header\r\n')
        vertices = b''.join(struct.pack('>Bdff',255,0,x,y) for x,y in [(0,0),(2,0),(2,2),(0,2)])
        big = header+vertices+struct.pack('>B4H',4,0,1,2,3)
        upload('big.ply', big, 'big.ply · 2 三角面')
        if len(sys.argv)==1:
            upload('cr.obj', b'v 0 0 0\rv 2 0 0\rv 0 3 0\rf 1 2 3', 'cr.obj · 1 三角面')
            upload('cr.off', b'OFF\r3 1 0\r0 0 0\r2 0 0\r0 3 0\r3 0 1 2', 'cr.off · 1 三角面')
            cr_header = header.replace(b'\r\n', b'\r').replace(b'\n', b'\r')
            upload('cr.ply', cr_header+big[len(header):], 'cr.ply · 2 三角面')
        assert convert('stl') == mesh
        upload('truncated.ply', big[:-1], 'PLY 数据不完整')
        upload('range.ply', big[:-1]+bytes([4]), 'PLY 面索引超出范围')
        upload('bad.obj', b'v 0 0 0\nf 1 2 3', '索引')
        upload('bad.stl', bytes(80), '不完整')
        check_distant_fit(page, upload, convert)
        check_gltf_strips_and_fans(upload, convert)
        tri = struct.pack('<12fH', 0,0,1, 0,0,0, 1,0,0, 0,1,0, 0)
        large_mesh = bytes(80)+struct.pack('<I', 33000)+tri*33000
        upload('mesh.stl', large_mesh, '33,000 三角面')
        assert page.evaluate('parts.length') == 2
        with page.expect_download() as blocks:
            page.click('#export')
        assert blocks.value.path().read_bytes() == large_mesh
        binary = convert('bply')
        head, data = binary.split(b'end_header\n',1)
        assert b'format binary_little_endian 1.0' in head and len(data)==33000*49
        assert struct.unpack_from('<Biii',data,len(data)-13)==(3,98997,98998,98999)
        upload('blocks.ply',binary,'blocks.ply · 33,000 三角面')
        assert convert('stl') == large_mesh
        upload('blocks.off', convert('off'), 'blocks.off · 33,000 三角面')
        assert convert('stl') == large_mesh
        # The embedded buffer spans two worker uploads and exceeds 1 MiB.
        upload('blocks.gltf', convert('gltf'), 'blocks.gltf · 33,000 三角面')
        assert page.evaluate('parts.length') == 2
        assert convert('stl') == large_mesh
        upload('mesh.obj', b'v 0 0 0\nv 1 0 0\nv 0 1 0\n'+b'f 1 2 3\n'*140000, '140,000 三角面')
        assert page.evaluate('parts.length') == 5
        page.click('#fit')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        if len(sys.argv) == 1:  # Current build, not the previous release ZIP.
            # Viewed from +X, the tall side at +Y must be on the right.
            upload('side.obj', b'v 0 0 0\nv 0 2 0\nv 0 2 2\nf 1 2 3', '1 三角面')
            page.select_option('#preset', 'right')
            assert page.evaluate("""() => {
                draw();
                return new Promise(resolve => requestAnimationFrame(() => {
                    const pixel = new Uint8Array(4);
                    const dx = Math.floor(Math.min(canvas.width, canvas.height)/6);
                    function alpha(offset) {
                        gl.readPixels((canvas.width>>1)+offset,canvas.height>>1,1,1,
                                      gl.RGBA,gl.UNSIGNED_BYTE,pixel);
                        return pixel[3];
                    }
                    resolve(alpha(dx)>0 && alpha(-dx)===0);
                }));
            }""")
        print('Offline large mesh checks passed')
    assert not errors, errors
    browser.close()
print('All 11 offline downloads passed.')
