"""Time binary STL export, its vertex precision check and import on a grid."""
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


def traced(call, *args):
    # Measure peak allocations separately so tracing doesn't affect timings.
    tracemalloc.start()
    try:
        result = call(*args)
        return result, tracemalloc.get_traced_memory()[1] / 2**20
    finally:
        tracemalloc.stop()


def worker(baseline, output, grid_size, shuffle_faces):
    server = baseline.resolve() if baseline else SERVER
    sys.path.insert(0, str(server.parent))
    mcp = runpy.run_path(str(server))
    import numpy as np
    from preview_bench import grid

    points, faces = grid(grid_size)
    if shuffle_faces:
        # Preserve winding and give both workers the same triangle order.
        np.random.default_rng(51).shuffle(faces)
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
    data, peak = traced(encode)
    if data != expected:
        raise ValueError("Traced export changed STL bytes")
    print(f"{server}: {count} triangles, median of 5 runs, "
          f"export {median(times):.2f} ms, peak traced allocations {peak:.2f} MiB")
    output.write_bytes(expected)
    del data

    # The full export above includes this pass, but the output buffer and
    # normal calculation can mask changes to its peak allocations.
    check = mcp["stl_points"]
    times = []
    for _ in range(5):
        start = perf_counter()
        check(points)
        times.append((perf_counter() - start) * 1000)
    rounded, peak = traced(check, points)
    if rounded.tobytes() != points.astype(np.float32).astype(np.float64).tobytes():
        raise ValueError("STL precision check changed vertex coordinates")
    print(f"Vertex check {median(times):.2f} ms, peak traced allocations {peak:.2f} MiB")
    del rounded

    read = mcp["read_stl"]
    (vertices, triangles), peak = traced(read, expected, count)
    if not np.array_equal(vertices[triangles], points.astype(np.float32)[faces]):
        raise ValueError("STL import changed triangle coordinates or order")
    times = []
    for _ in range(5):
        start = perf_counter()
        v, f = read(expected, count)
        times.append((perf_counter() - start) * 1000)
        if not np.array_equal(v, vertices) or not np.array_equal(f, triangles):
            raise ValueError("STL import changed between runs")
    print(f"Import {median(times):.2f} ms, peak traced allocations {peak:.2f} MiB")
    with output.with_suffix(".npy").open("wb") as stream:
        np.save(stream, vertices)
        np.save(stream, triangles)


def benchmark(folder, baseline, grid_size, shuffle_faces):
    before, after = folder / "before.stl", folder / "after.stl"
    command = [sys.executable, __file__, "--grid-size", str(grid_size)]
    if shuffle_faces:
        command.append("--shuffle-faces")
    command.append("--worker")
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
    parser.add_argument("--grid-size", type=int, default=250, help="Cells per side (1 to 500)")
    parser.add_argument("--shuffle-faces", action="store_true",
                        help="Shuffle triangles with a fixed seed before timing")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.grid_size <= 500:
        parser.error("Use 1 to 500 cells per side for up to 500,000 triangles")
    if args.worker:
        worker(args.baseline, args.worker, args.grid_size, args.shuffle_faces)
    else:
        with TemporaryDirectory() as tmp:
            benchmark(Path(tmp), args.baseline, args.grid_size, args.shuffle_faces)
