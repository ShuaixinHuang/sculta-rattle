"""Exercise camera editing on the packaged file:// viewer without network access."""
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build/Sculta-Studio.zip'


def scrub(view, frame):
    view.eval_on_selector('#scrub', """(slider, f) => {
        slider.value = f;
        slider.dispatchEvent(new Event('input'));
    }""", frame)


def camera_file(data):
    return dict(name='shot.camera.json', mimeType='application/json',
                buffer=json.dumps(data).encode())


with TemporaryDirectory() as tmp, sync_playwright() as pw:
    with ZipFile(source) as archive:
        archive.extractall(tmp)
    browser = pw.chromium.launch(args=['--use-angle=swiftshader'])
    page = browser.new_page(offline=True)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto((Path(tmp) / 'index.html').as_uri())
    page.set_default_timeout(15000)
    page.locator('#fields input').first.fill('0')
    assert page.is_disabled('#direct')
    page.select_option('#model', 'Bastion')
    page.click('#direct')
    page.frame_locator('#stage iframe').locator('#deck').wait_for()
    view = page.frames[-1]
    assert 'Bastion.obj' in view.inner_text('#info')
    assert view.locator('#marks button').count() == 5
    initial = view.evaluate('yaw')
    scrub(view, 90)
    assert math.isclose(view.evaluate('yaw'), initial + math.pi)
    scrub(view, 180)
    assert math.isclose(view.evaluate('yaw'), initial + 2 * math.pi)
    view.click('#next')
    assert view.input_value('#scrub') == '180'
    view.click('#prev')
    assert view.input_value('#scrub') == '179'

    view.select_option('#motion', 'push')
    view.click('#apply')
    scrub(view, 90)
    assert math.isclose(view.evaluate('zoom'), 1.4)
    view.select_option('#curve', 'cut')
    assert view.evaluate('zoom') == 1
    scrub(view, 180)
    assert view.evaluate('zoom') == 1.8
    view.select_option('#curve', 'linear')
    scrub(view, 60)
    view.click('#plus')
    edited = view.evaluate('zoom')
    view.click('#key')
    view.click('#key')
    assert view.locator('#marks button').count() == 3
    view.click('#remove')
    assert view.locator('#marks button').count() == 2
    view.click('#undo')
    assert math.isclose(view.evaluate('zoom'), edited)
    view.select_option('#aspect', 'tall')
    view.wait_for_function('canvas.width === 720 && canvas.height === 1280')
    with page.expect_download() as event:
        view.click('#saveTake')
    shot = json.loads(event.value.path().read_bytes())
    assert shot['aspect'] == 'tall' and len(shot['keys']) == 3
    assert [key['frame'] for key in shot['keys']] == [0, 60, 180]

    view.select_option('#aspect', 'square')
    view.wait_for_function('canvas.width === 960 && canvas.height === 960')
    view.set_input_files('#takeFile', camera_file(shot))
    view.wait_for_function("canvas.width === 720 && canvas.height === 1280")
    view.click('#marks [data-frame="60"]')
    assert math.isclose(view.evaluate('zoom'), edited)
    for keys in [[], shot['keys'][::-1], [dict(shot['keys'][0], zoom=-1)]]:
        view.set_input_files('#takeFile', camera_file(dict(shot, keys=keys)))
        view.wait_for_function("document.querySelector('#guide').textContent.includes('无效')")
        assert math.isclose(view.evaluate('zoom'), edited)
        assert view.locator('#marks button').count() == 3
        view.eval_on_selector('#guide', "e => e.textContent = ''")

    view.fill('#seconds', '1')
    view.press('#seconds', 'Tab')
    assert view.input_value('#scrub') == '10'
    view.click('#play')
    view.wait_for_function("Number(document.querySelector('#scrub').value) > 10")
    view.click('#plus')
    assert '播放' in view.inner_text('#play')
    view.select_option('#aspect', 'wide')
    view.wait_for_function('canvas.width === 1280 && canvas.height === 720')
    if view.is_enabled('#record'):
        with page.expect_download() as event:
            view.click('#record')
        assert event.value.suggested_filename == 'Bastion.webm'
        assert event.value.path().read_bytes().startswith(bytes.fromhex('1a45dfa3'))
    page.set_viewport_size({'width': 375, 'height': 800})
    assert view.evaluate('document.documentElement.scrollWidth <= innerWidth')
    view.click('#back')
    page.locator('#stage').wait_for(state='hidden')
    assert page.input_value('#model') == 'Bastion'

    page.goto((Path(tmp) / 'large.html').as_uri())
    assert page.is_disabled('#director')
    for name in ['box', 'frustum']:
        page.set_input_files('#pick', Path(tmp) / 'models' / (name + '.obj'))
        page.wait_for_function("s => document.querySelector('#info').textContent.includes(s)",
                               arg=name + '.obj · 12')
        page.click('#director')
        assert page.is_disabled('#undo')
        assert page.input_value('#seconds') == '6'
        page.click('#apply')
        assert not page.is_disabled('#undo')
        page.click('#play')
    assert not errors, errors
    browser.close()
print('Offline Director editing and camera track checks passed.')
