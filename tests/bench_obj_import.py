"""Benchmark plain, textured and relative OBJ indices after make."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from io import BytesIO
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

SERVER = Path(__file__).resolve().parents[1] / "tools" / "sculta_mcp.py"
CASES = {"sphere": 259200, "torus": 262144, "textured": 131072, "relative": 131072}


def fixtures(folder):
    sys.path.insert(0, str(SERVER.parent))
    import numpy as np
    import sculta_mcp as mcp

    mesh = mcp.md.Manifold.sphere(1, 720).to_mesh64()
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    (folder / "sphere.obj").write_bytes(mcp.encode_mesh("obj", mesh.vert_properties[:, :3], faces))
    data = subprocess.check_output([str(mcp.CLI), "torus", "8", "2", "512", "256"])
    (folder / "torus.obj").write_bytes(data)

    # Use the same unit sphere in both external OBJ layouts. Its positions
    # are also vertex normals. Project XY to the unit square for texture UVs.
    mesh = mcp.md.Manifold.sphere(1, 512).to_mesh64()
    points = mesh.vert_properties[:, :3].tolist()
    faces = mesh.tri_verts.tolist()
    for name in ("textured", "relative"):
        path = folder / f"{name}.obj"
        with path.open("w", encoding="ascii", newline="\n") as stream:
            stream.writelines(f"v {x} {y} {z}\n" for x, y, z in points)
            if name == "textured":
                stream.writelines(f"vt {(x+1)/2:.6f} {(y+1)/2:.6f}\n" for x, y, _ in points)
                stream.writelines(f"vn {x:.8f} {y:.8f} {z:.8f}\n" for x, y, z in points)
                refs = [f"{i}/{i}/{i}" for i in range(1, len(points)+1)]
            else:
                refs = [str(i) for i in range(-len(points), 0)]
            stream.writelines(f"f {refs[a]} {refs[b]} {refs[c]}\n" for a, b, c in faces)
        if path.stat().st_size > 16*1024**2:
            raise ValueError("OBJ fixture exceeds the import limit")


def worker(server, folder):
    sys.path.insert(0, str(server.parent))
    read = runpy.run_path(str(server))["read_obj"]
    import numpy as np

    for name, count in CASES.items():
        data = (folder.parent / f"{name}.obj").read_bytes()
        vertices, triangles = read(BytesIO(data), count)  # Warm up first.
        if len(triangles) != count:
            raise ValueError("Unexpected triangle count")
        times = []
        for _ in range(5):
            start = perf_counter()
            points, faces = read(BytesIO(data), count)
            times.append((perf_counter() - start) * 1000)
            if not (np.array_equal(points.view(np.uint64), vertices.view(np.uint64))
                    and np.array_equal(faces, triangles)):
                raise ValueError("Imported coordinates or indices changed between runs")

        # Trace separately so the allocator instrumentation doesn't affect timings.
        tracemalloc.start()
        try:
            read(BytesIO(data), count)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        print(f"{name}: {count:,} triangles, median {median(times):.2f} ms, "
              f"peak traced allocations {peak/2**20:.2f} MiB", flush=True)
        with (folder / f"{name}.npy").open("wb") as stream:
            np.save(stream, vertices)
            np.save(stream, triangles)


def benchmark(folder, baseline):
    fixtures(folder)
    for label, server in (("baseline", baseline), ("current", SERVER)):
        if server:
            output = folder / label
            output.mkdir()
            print(label, server, flush=True)
            subprocess.run([sys.executable, __file__, "--worker", output,
                            "--server", server.resolve()], check=True)
            if (output / "textured.npy").read_bytes() != (output / "relative.npy").read_bytes():
                raise ValueError(f"{label}: equivalent OBJ index layouts produced different geometry")
    if baseline:
        for name in CASES:
            before = folder / "baseline" / f"{name}.npy"
            after = folder / "current" / f"{name}.npy"
            if before.read_bytes() != after.read_bytes():
                raise ValueError(f"{name} import differs between versions")
        print("Identical vertex and triangle arrays for all fixtures")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/sculta_mcp.py")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--server", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.server, args.worker)
    else:
        with TemporaryDirectory() as tmp:
            benchmark(Path(tmp), args.baseline)
