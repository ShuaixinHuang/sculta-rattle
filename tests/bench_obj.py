"""Measure OBJ encoding for one mesh and a two-part assembly."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

SERVER = Path(__file__).resolve().parents[1] / "tools" / "sculta_mcp.py"


def measure(path, count, encode):
    expected = encode()  # Warm up before timing.
    if expected.count(b"\nf ") != count:
        raise ValueError("Unexpected OBJ triangle count")
    times = []
    for _ in range(5):
        start = perf_counter()
        data = encode()
        times.append((perf_counter() - start) * 1000)
        if data != expected:
            raise ValueError("OBJ changed between runs")
    # Trace separately so allocation tracking doesn't affect timings.
    tracemalloc.start()
    try:
        data = encode()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    if data != expected:
        raise ValueError("Traced OBJ differs from timed output")
    print(f"{path.stem}: {count:,} triangles, {len(data):,} bytes, "
          f"median {median(times):.2f} ms, peak traced allocations {peak/2**20:.2f} MiB")
    path.write_bytes(expected)


def worker(server, folder):
    sys.path.insert(0, str(server.parent))
    mcp = runpy.run_path(str(server))
    import manifold3d as md
    import numpy as np

    mesh = md.Manifold.sphere(1, 720).to_mesh64()
    xyz, faces = mesh.vert_properties[:, :3], np.asarray(mesh.tri_verts, dtype=np.int64)
    measure(folder / "mesh.obj", len(faces), lambda: mcp["encode_mesh"]("obj", xyz, faces))

    ball = md.Manifold.sphere(1, 312)
    parts = {"left": dict(solid=ball), "right": dict(solid=ball.translate((3, 0, 0)))}
    shifts = {"left": np.zeros(3), "right": np.array([2., 0., 0.])}
    measure(folder / "assembly.obj", 2*ball.num_tri(),
            lambda: mcp["export_geometry"](parts, shifts)[0])


def benchmark(baseline):
    # Each checkout must import its own mesh and assembly modules.
    with TemporaryDirectory() as tmp:
        for name, server in [("baseline", baseline), ("current", SERVER)]:
            if server:
                folder = Path(tmp) / name
                folder.mkdir()
                print(name, server, flush=True)
                subprocess.run([sys.executable, __file__, "--worker", folder,
                                "--server", server.resolve()], check=True)
        if baseline:
            for name in ("mesh.obj", "assembly.obj"):
                before = Path(tmp) / "baseline" / name
                after = Path(tmp) / "current" / name
                if before.read_bytes() != after.read_bytes():
                    raise ValueError(f"{name} differs between versions")
            print("Identical OBJ bytes for both fixtures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/sculta_mcp.py")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--server", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.server, args.worker)
    else:
        benchmark(args.baseline)
