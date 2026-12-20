"""Build a portable Studio + CLI distribution with Python 3.10+ and rustc."""
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    system = platform.system()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64",
            "arm64": "arm64"}[platform.machine().lower()]
    target = {"Darwin": "macOS", "Linux": "Linux", "Windows": "Windows"}[system]
    name = f"Sculta-{target}-{arch}"
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / name
        folder.mkdir()
        src = (ROOT / "src/main.rt").read_text(encoding="utf-8")
        first, _, code = src.partition("\n")
        if first != "#![dialect(Rust)]":
            raise ValueError("Unexpected source dialect")
        rs = Path(tmp) / "main.rs"
        rs.write_text(code, encoding="utf-8")
        exe = folder / ("sculta-rattle.exe" if os.name == "nt" else "sculta-rattle")
        subprocess.run(["rustc", "--edition=2021", "-D", "warnings", "-O",
                        str(rs), "-o", str(exe)], check=True)
        subprocess.run([sys.executable, str(ROOT / "tests/geometry.py"), str(exe)], check=True)
        with zipfile.ZipFile(ROOT / "downloads/Sculta-Studio.zip") as studio:
            studio.extractall(folder / "Studio")
        page, = (folder / "Studio").rglob("index.html")
        for item in ("LICENSE", "NOTICE.md", "src/main.rt", "tools/desktop.py"):
            dest = folder / item
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / item, dest)
        (folder / "START.txt").write_text(
            f"Sculta {target} {arch}\nOpen {page.relative_to(folder)} in your browser.\n"
            "在浏览器打开以上文件。命令行示例请在解压目录运行。\n"
            "CLI example from the extracted folder (Command Prompt on Windows)\n"
            + ("sculta-rattle.exe" if os.name == "nt" else "./sculta-rattle")
            + " box 40 24 12 > box.obj\nRust compatibility build. GPL-3.0-or-later.\n"
            "https://github.com/ShuaixinHuang/sculta-rattle\n", encoding="utf-8")
        archive = Path(shutil.make_archive(str(out/name), "zip", tmp, name))
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError("Archive verification failed")
            z.extractall(Path(tmp)/"verify")
        binary = Path(tmp)/"verify"/name/exe.name
        binary.chmod(0o755)
        obj = subprocess.check_output([str(binary),"box","40","24","12"])
        if not any(line.startswith(b"f ") for line in obj.splitlines()):
            raise ValueError("No OBJ faces in packaged CLI output")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        print(archive.name, digest)


if __name__ == "__main__":
    main()
