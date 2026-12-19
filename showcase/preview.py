"""Embed the complete English film as a lightweight silent README loop."""
from pathlib import Path
from subprocess import run
from PIL import Image

target = Path("showcase/demo.webp")
run(["ffmpeg", "-v", "error", "-y", "-i", "showcase/Sculta-Rattle-EN.mp4",
     "-an", "-vf", "fps=12,scale=640:360:flags=lanczos", "-c:v", "libwebp_anim",
     "-quality", "47", "-loop", "0", str(target)], check=True)
with Image.open(target) as film:
    assert film.is_animated and film.info["loop"] == 0
    elapsed = 0
    for i in range(film.n_frames):
        film.seek(i)
        film.load()
        elapsed += film.info["duration"]
    assert abs(elapsed - 18000) < 100
    print(f"{film.n_frames} frames, {elapsed} ms, {target.stat().st_size} bytes")
