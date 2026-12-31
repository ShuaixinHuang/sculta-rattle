"""Time exact welding and shell repair on 100,000 input triangles."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import gc
from pathlib import Path
import runpy
from statistics import median
from time import perf_counter
import tracemalloc

import manifold3d as md
import numpy as np

CURRENT = Path(__file__).resolve().parents[1] / "tools" / "mesh_ops.py"


def measure(name, versions, points, faces, expected):
    points.flags.writeable = faces.flags.writeable = False

    def verify(result):
        vertices, triangles, patches = result
        if patches:
            raise ValueError("Unexpected hole filling")
        for actual, reference in zip((vertices, triangles), expected):
            if (actual.shape != reference.shape or actual.dtype != reference.dtype
                    or actual.tobytes() != reference.tobytes()):
                raise ValueError("Repaired coordinates or triangle indices changed")

    print(f"{name}: {len(points):,} vertices, {len(faces):,} triangles", flush=True)
    samples = [(path, repair, []) for path, repair in versions]
    for _, repair, _ in samples:
        verify(repair(points, faces, False))  # Warm up imports and caches.
    for i in range(5):
        for _, repair, times in (samples if i % 2 == 0 else samples[::-1]):
            gc.collect()  # Release any previous Trimesh reference cycles.
            start = perf_counter()
            result = repair(points, faces, False)
            times.append((perf_counter() - start) * 1000)
            verify(result)
            del result

    # Allocation tracing slows down Python code. Measure it separately.
    for path, repair, times in samples:
        gc.collect()
        tracemalloc.start()
        try:
            result = repair(points, faces, False)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        verify(result)
        print(f"{path}: median {median(times):.2f} ms, "
              f"peak traced allocations {peak/2**20:.2f} MiB", flush=True)


def benchmark(baseline):
    paths = [baseline, CURRENT] if baseline else [CURRENT]
    versions = [(path, runpy.run_path(str(path))["repair_mesh"]) for path in paths]
    mesh = md.Manifold.sphere(1, 444).to_mesh64()
    # Keep even the split-corner fixture within the OBJ byte budget.
    points = np.round(mesh.vert_properties[:, :3], 6)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    if len(faces) != 98568:
        raise ValueError("Unexpected sphere tessellation")
    vertices, inverse = np.unique(points, axis=0, return_inverse=True)
    expected = vertices, inverse.reshape(-1)[faces].astype(np.int64)
    dirty = np.vstack((faces, faces[:716, ::-1], faces[:716, [0, 0, 2]]))
    measure("indexed", versions, points, dirty, expected)
    for label, stride in (("one reversed face", len(faces)), ("one third reversed", 3)):
        mixed = dirty.copy()
        mixed[:len(faces):stride] = faces[::stride, ::-1]
        measure(label, versions, points, mixed, expected)
    measure("split corners", versions, points[dirty].reshape(-1, 3),
            np.arange(dirty.size, dtype=np.int64).reshape(-1, 3), expected)
    sparse = np.zeros((500000, 3))
    sparse[:len(points)*10:10] = points
    measure("unused vertices", versions, sparse, dirty * 10, expected)
    print("All repairs matched the clean sphere's sorted vertices and remapped faces byte for byte")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/mesh_ops.py")
    benchmark(parser.parse_args().baseline)
