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


def save_camera(page, view):
    with page.expect_download() as event:
        view.click('#saveTake')
    return json.loads(event.value.path().read_bytes())


def check_imports(page, track):
    def drop(name, text):
        page.evaluate("""([name, content]) => {
            const transfer = new DataTransfer();
            transfer.items.add(new File([content], name));
            document.dispatchEvent(new DragEvent('drop', {dataTransfer: transfer}));
        }""", [name, text])

    # A failure after the first GPU upload must release only the new buffers.
    page.evaluate("window.previousMesh = scene")
    drop('broken.obj', 'v 0 0 0\nv 1 0 0\nv 0 1 0\n' + 'f 1 2 3\n' * 32769 + 'f 1 2 4\n')
    page.wait_for_function("document.querySelector('#info').textContent.includes('索引')")
    assert page.evaluate("scene === previousMesh && !incoming.length && gl.isBuffer(parts[0][0])")
    drop('notes.txt', 'unrelated')
    drop('bad.camera.json', '{}')
    page.wait_for_function("document.querySelector('#guide').textContent.includes('无效')")
    assert save_camera(page, page) == track
    assert page.is_enabled('#undo')

    drop('new.CAMERA.JSON', json.dumps(dict(track, aspect='tall')))
    page.wait_for_function("document.querySelector('#aspect').value === 'tall'")
    assert page.evaluate("scene === previousMesh")
    page.press('#scrub', 'Control+z')
    assert save_camera(page, page) == track

    # A slow file must not override newer edits even if undo restored the same object.
    page.evaluate("""async track => {
        let finish;
        const pending = director.loadTake({size: 100, text: () => new Promise(r => finish = r)});
        document.querySelector('#remove').click();
        document.querySelector('#undo').click();
        finish(JSON.stringify({...track, aspect: 'square'}));
        await pending;
    }""", track)
    assert save_camera(page, page) == track


def check_closeups(page):
    def markers():
        return page.locator('#marks button').evaluate_all(
            'buttons => buttons.map(b => Number(b.dataset.frame))')

    def pose(frame):
        scrub(page, frame)
        return page.evaluate('[yaw, pitch, zoom, panX, panY]')

    # Capture a framing adjustment without requiring an explicit key update.
    start, end = pose(0), pose(180)
    pose(90)
    page.click('#plus')
    close = page.evaluate('[yaw, pitch, zoom, panX, panY]')
    assert close[2] > start[2]
    assert page.input_value('#holdSeconds') == '1'
    page.click('#hold')
    assert page.input_value('#seconds') == '7'
    assert markers() == [0, 45, 90, 120, 165, 210]
    assert pose(90) == pose(105) == pose(120) == close
    assert pose(0) == start and pose(210) == end
    held = save_camera(page, page)
    assert held['version'] == 1 and held['length'] == 210
    check_imports(page, held)

    page.click('#undo')
    assert markers() == [0, 45, 90, 135, 180]
    page.click('#redo')
    assert pose(105) == close
    page.press('#hold', 'Control+z')
    assert page.input_value('#seconds') == '6'
    page.press('#hold', 'Control+Shift+z')
    assert page.input_value('#seconds') == '7'
    page.click('#undo')

    # Splitting an interpolated segment must preserve both adjacent poses.
    middle = pose(24)
    page.select_option('#holdSeconds', '2')
    page.click('#hold')
    assert page.is_disabled('#redo')
    assert markers() == [0, 24, 84, 105, 150, 195, 240]
    assert pose(24) == pose(53) == pose(84) == middle
    assert pose(240) == end
    page.set_input_files('#takeFile', camera_file(held))
    page.wait_for_function("document.querySelector('#seconds').value === '7'")
    assert pose(90) == pose(105) == pose(120) == close
    assert save_camera(page, page) == held

    page.click('#undo')
    page.click('#undo')
    assert pose(0) == start
    page.select_option('#motion', 'detail')
    page.click('#apply')
    assert pose(0) == pose(180) == start
    assert pose(75) == pose(90) == pose(105)
    assert pose(90)[2] > start[2]
    # Read the reset position synchronously, before the next animation tick.
    assert page.eval_on_selector('#restart', """button => {
        button.click();
        return document.querySelector('#scrub').value;
    }""") == '0'
    page.wait_for_function("Number(document.querySelector('#scrub').value) > 0")
    scrub(page, 0)

    page.fill('#seconds', '57')
    page.press('#seconds', 'Tab')
    page.select_option('#holdSeconds', '3')
    page.click('#hold')
    assert page.input_value('#seconds') == '60'
    assert pose(0) == pose(90) == start
    full = markers()
    page.eval_on_selector('#hold', 'button => button.click()')
    assert page.input_value('#seconds') == '60' and markers() == full
    page.click('#undo')
    assert page.input_value('#seconds') == '57'
    scrub(page, 57 * 30)
    page.click('#hold')
    assert markers()[-2:] == [57 * 30, 60 * 30]
    assert pose(57 * 30) == pose(60 * 30) == start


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
    shot = save_camera(page, view)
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
        # Verify that the final hard cut reaches the recording canvas before stop.
        view.select_option('#curve', 'cut')
        view.evaluate("""() => {
            const original = CanvasRenderingContext2D.prototype.drawImage;
            CanvasRenderingContext2D.prototype.drawImage = function(source, ...args) {
                original.call(this, source, ...args);
                if (source === canvas) window.lastCapture = [Number($('scrub').value), zoom];
            };
        }""")
        with page.expect_download() as event:
            view.click('#record')
        assert view.evaluate('window.lastCapture') == [30, 1.8]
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
        assert page.is_disabled('#redo')
        assert page.input_value('#seconds') == '6'
        page.click('#apply')
        assert not page.is_disabled('#undo')
        page.click('#play')
    page.set_viewport_size({'width': 1280, 'height': 800})
    check_closeups(page)
    assert not errors, errors
    browser.close()
print('Offline Director editing and camera track checks passed.')
