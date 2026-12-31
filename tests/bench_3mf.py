"""Measure 3MF export and import near the 100,000-triangle limit."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from io import BytesIO
from pathlib import Path
import runpy
from statistics import median
from time import perf_counter
import tracemalloc
from zipfile import ZipFile

import manifold3d as md
import numpy as np

CURRENT = Path(__file__).resolve().parents[1] / "tools" / "three_mf.py"


def contents(data):
    # ZIP timestamps can differ even when every part is identical.
    with ZipFile(BytesIO(data)) as archive:
        return [(info.filename, archive.read(info)) for info in archive.infolist()]


def measure(label, versions, run, verify):
    samples = [(path, module, []) for path, module in versions]
    for path, module, _ in samples:
        verify(path, run(module))  # Warm up each version.

    # Alternate order to reduce bias from changes in system load.
    for i in range(5):
        for path, module, times in (samples if i % 2 == 0 else samples[::-1]):
            start = perf_counter()
            result = run(module)
            times.append((perf_counter() - start) * 1000)
            verify(path, result)
            del result

    # Keep allocation tracking outside the timed runs.
    for path, module, times in samples:
        tracemalloc.start()
        try:
            result = run(module)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        verify(path, result)
        print(f"{path}: {label} median {median(times):.2f} ms, "
              f"peak traced allocations {peak/2**20:.2f} MiB")


def benchmark(baseline):
    mesh = md.Manifold.sphere(1, 444).to_mesh64()
    points = mesh.vert_properties[:, :3]
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    paths = [baseline, CURRENT] if baseline else [CURRENT]
    versions = [(path, runpy.run_path(str(path))) for path in paths]
    data = versions[-1][1]["package"](points, faces)
    expected = contents(data)
    print(f"{len(faces):,} triangles, {len(data):,} bytes")

    def verify_export(path, result):
        if contents(result) != expected:
            raise ValueError(f"3MF parts differ for {path}")

    def verify_import(path, result):
        vertices, triangles, unit = result
        if unit != "millimeter":
            raise ValueError(f"3MF unit changed for {path}")
        for actual, original in ((vertices, points), (triangles, faces)):
            if (actual.shape != original.shape or actual.dtype != original.dtype
                    or actual.tobytes() != original.tobytes()):
                raise ValueError(f"3MF mesh differs for {path}")

    measure("export", versions, lambda m: m["package"](points, faces), verify_export)
    measure("import", versions, lambda m: m["unpack"](BytesIO(data)), verify_import)
    if baseline:
        print("All 3MF parts and imported arrays match byte for byte")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/three_mf.py")
    benchmark(parser.parse_args().baseline)
