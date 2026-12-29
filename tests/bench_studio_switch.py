"""Compare synchronous model-switch work in one or more offline Studio ZIPs."""
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright


def measure(browser, archive):
    with TemporaryDirectory() as tmp, ZipFile(archive) as bundle:
        index = Path(bundle.extract("index.html", tmp))
        page = browser.new_page(offline=True, viewport={"width": 1280, "height": 800})
        page.goto(index.as_uri())
        page.click("#wire")
        results = page.evaluate("""async () => {
            const model = document.querySelector('#model');
            const names = Object.keys(samples);
            const paint = draw;
            const rounds = [];
            for (let round = 0; round < 6; round++) {
                let draws = 0, faces = 0, ms = 0;
                for (const name of names) {
                    await new Promise(resolve => requestAnimationFrame(resolve));
                    model.value = name;
                    draw = () => { draws++; faces += polys.length; paint(); };
                    const start = performance.now();
                    model.dispatchEvent(new Event('change'));
                    ms += performance.now() - start;
                    draw = paint;
                    if (kind !== name || obj !== samples[name]) throw Error(name);
                }
                if (round) rounds.push({ms, draws, faces, switches: names.length});
            }
            return rounds;
        }""")
        page.close()
    print(f"{archive}: {results[0]['switches']} wireframe switches, median of 5 rounds, "
          f"{median(r['draws'] for r in results)} draws, "
          f"{median(r['faces'] for r in results)} faces, "
          f"{median(r['ms'] for r in results):.1f} ms in change handlers")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-angle=swiftshader"])
        for archive in sys.argv[1:] or ["downloads/Sculta-Studio.zip"]:
            measure(browser, archive)
        browser.close()
