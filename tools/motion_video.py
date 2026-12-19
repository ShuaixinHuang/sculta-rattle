"""Shared 960 x 540 RGB frame encoder."""
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def encode(frames, fps):
    from imageio_ffmpeg import get_ffmpeg_exe
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"motion.mp4"
        cmd = [get_ffmpeg_exe(), "-loglevel", "error", "-f", "rawvideo",
               "-pix_fmt", "rgb24", "-s", "960x540", "-r", str(fps),
               "-i", "pipe:0", "-an", "-c:v", "libx264", "-threads", "2",
               "-pix_fmt", "yuv420p", "-crf", "17", "-movflags", "+faststart", str(path)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as proc:
            try:
                for frame in frames:
                    proc.stdin.write(frame)
                proc.stdin.close()
                if proc.wait(timeout=60):
                    raise RuntimeError("MP4 encoding failed")
            finally:
                if proc.poll() is None:
                    proc.kill()
        return path.read_bytes()
