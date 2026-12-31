"""Time binary STL export and import separately for 125,000 triangles."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from pathlib import Path
import runpy
from statistics import median
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

SERVER = Path(__file__).resolve().parents[1] / "tools" / "sculta_mcp.py"


def worker(baseline, output):
    server = baseline.resolve() if baseline else SERVER
    sys.path.insert(0, str(server.parent))
    mcp = runpy.run_path(str(server))
    import numpy as np
    from preview_bench import grid

    points, faces = grid(250)
    count = len(faces)

    def encode():
        if "encode_mesh" in mcp:
            # Include orientation checks against the original coordinates.
            return mcp["binary_stl"](points, faces, count)
        # The previous export path converted both arrays to Python lists.
        rounded = mcp["stl_points"](points)
        return mcp["binary_stl"](rounded.tolist(), faces.tolist(), count, checked=True)

    expected = encode()  # warm up before timing
    if len(expected) != 84 + 50 * count or struct.unpack_from("<I", expected, 80)[0] != count:
        raise ValueError("Invalid STL length or triangle count")
    times = []
    for _ in range(5):
        start = perf_counter()
        data = encode()
        times.append((perf_counter() - start) * 1000)
        if data != expected:
            raise ValueError("STL bytes changed between runs")
    print(f"{server}: {count} triangles, median of 5 runs, export {median(times):.2f} ms")
    output.write_bytes(expected)

    # Sample peak allocations separately so tracing doesn't affect the timings.
    read = mcp["read_stl"]
    tracemalloc.start()
    vertices, triangles = read(expected, count)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    if not np.array_equal(vertices[triangles], points.astype(np.float32)[faces]):
        raise ValueError("STL import changed triangle coordinates or order")
    times = []
    for _ in range(5):
        start = perf_counter()
        v, f = read(expected, count)
        times.append((perf_counter() - start) * 1000)
        if not np.array_equal(v, vertices) or not np.array_equal(f, triangles):
            raise ValueError("STL import changed between runs")
    print(f"Import {median(times):.2f} ms, peak traced allocations {peak/2**20:.2f} MiB")
    with output.with_suffix(".npy").open("wb") as stream:
        np.save(stream, vertices)
        np.save(stream, triangles)


def benchmark(folder, baseline):
    before, after = folder / "before.stl", folder / "after.stl"
    command = [sys.executable, __file__, "--worker"]
    if baseline:
        subprocess.run([*command, before, "--baseline", baseline], check=True)
    subprocess.run([*command, after], check=True)
    if baseline:
        if before.read_bytes() != after.read_bytes():
            raise ValueError("STL bytes differ between versions")
        if before.with_suffix(".npy").read_bytes() != after.with_suffix(".npy").read_bytes():
            raise ValueError("Imported vertices or triangle indices differ between versions")
        print(f"Identical STL output ({after.stat().st_size:,} bytes) and imported arrays")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/sculta_mcp.py")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.baseline, args.worker)
    else:
        with TemporaryDirectory() as tmp:
            benchmark(Path(tmp), args.baseline)
