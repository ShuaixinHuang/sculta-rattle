"""Measure 3MF packaging near the 100,000-triangle limit."""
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


def traced_export(package, points, faces):
    # Keep allocation tracking outside the timed runs.
    tracemalloc.start()
    try:
        data = package(points, faces)
        return data, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def benchmark(baseline):
    mesh = md.Manifold.sphere(1, 444).to_mesh64()
    points = mesh.vert_properties[:, :3]
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    paths = [baseline, CURRENT] if baseline else [CURRENT]
    versions = [(path, runpy.run_path(str(path))["package"], []) for path in paths]
    expected = None
    for path, package, _ in versions:
        parts = contents(package(points, faces))  # Warm up each version.
        if expected is None:
            expected = parts
        elif parts != expected:
            raise ValueError(f"3MF parts differ for {path}")

    # Alternate order to reduce bias from changes in system load.
    for i in range(5):
        for path, package, times in (versions if i % 2 == 0 else versions[::-1]):
            start = perf_counter()
            data = package(points, faces)
            times.append((perf_counter() - start) * 1000)
            if contents(data) != expected:
                raise ValueError(f"3MF parts changed between runs for {path}")
    for path, package, times in versions:
        data, peak = traced_export(package, points, faces)
        if contents(data) != expected:
            raise ValueError(f"Traced 3MF differs from timed output for {path}")
        print(f"{path}: {len(faces):,} triangles, {len(data):,} bytes, "
              f"median {median(times):.2f} ms, peak traced allocations {peak/2**20:.2f} MiB")
    if baseline:
        print("All 3MF part names and contents match byte for byte")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/three_mf.py")
    benchmark(parser.parse_args().baseline)
