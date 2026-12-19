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
    assert not errors, errors
    browser.close()
print('All 11 offline downloads passed.')
