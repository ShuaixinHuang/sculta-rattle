"""End-to-end checks through the installed Sculta entry point."""
from pathlib import Path
import subprocess
import tempfile

bin_dir = Path('build').resolve()
script = b'flange = box(4, 2, 0.4) | cut(cyl(0.5, 1))\n'
with tempfile.TemporaryDirectory() as root:
    def run(name, *args):
        return subprocess.check_output([bin_dir / name, *args], cwd=root, input=script)

    for primitive in [('box', '4', '2', '1'), ('frustum', '4', '2', '2', '1', '3')]:
        assert run('sculta', *primitive) == run('sculta-rattle', *primitive)
    assert run('sculta', 'spec', '--gbnf') == run('forma', 'spec', '--gbnf')
    for ext in ['obj', 'stl', 'glb', '3mf', 'step']:
        out = Path(root, 'part.' + ext)
        run('sculta', 'eval', '--strict', '--out', out, '-')
        assert out.stat().st_size > 64, ext
    run('sculta', 'render', '--out', 'view.png', '-')
    run('sculta', 'draw', '--out', 'view.svg', '-')
    assert Path(root, 'view.png').read_bytes().startswith(b'\x89PNG')
    assert '<svg' in Path(root, 'view.svg').read_text()
    for service in ['mcp', 'server']:
        assert (bin_dir / ('forma-' + service)).is_file()
