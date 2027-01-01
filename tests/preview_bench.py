"""Measure CPU four-view PNG generation, excluding model I/O and MCP overhead."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from pathlib import Path
import runpy
from statistics import median
from time import perf_counter
import tracemalloc

import numpy as np

RENDERER = Path(__file__).resolve().parents[1] / "tools" / "mesh_ops.py"


def grid(n):
    v, u = np.mgrid[0:n+1, 0:n+1] / n
    p = np.stack([u, v, .2*np.sin(10*u)*np.cos(8*v)], axis=-1).reshape(-1, 3)
    ids = np.arange(len(p)).reshape(n+1, n+1)[:-1, :-1].reshape(-1, 1)
    return p, np.vstack([ids+[0, 1, n+1], ids+[1, n+2, n+1]])


def diagonal_box(layers):
    """Subdivide a closed box along Z so its long walls are edge-on from above."""
    xy = np.array([[0,0], [100,100], [98,102], [-2,2]])
    z = np.repeat(np.linspace(0, 10, layers+1), 4)
    points = np.column_stack((np.tile(xy, (layers+1, 1)), z))
    i = np.arange(4*layers)
    j = i - i%4 + (i+1)%4
    walls = np.vstack((np.column_stack((i, j, j+4)), np.column_stack((i, j+4, i+4))))
    cap = np.array([[0,1,2], [0,2,3]])
    return points, np.vstack((walls, cap[:, ::-1], cap + 4*layers))


def slanted_box(layers):
    """Shear the box so its subdivided walls cover thin diagonal strips."""
    points, faces = diagonal_box(layers)
    points[:, 1] += points[:, 2]/8
    return points, faces


def bench(renderers, points, faces):
    points.setflags(write=False)
    faces.setflags(write=False)
    expected = None
    times = {label: [] for label, _ in renderers}
    # Warm up each renderer once, then alternate the order of timed runs.
    for i in range(6):
        for label, render in (renderers if i % 2 == 0 else reversed(renderers)):
            start = perf_counter()
            data = render(points, faces, 192)
            elapsed = perf_counter() - start
            if i:
                times[label].append(elapsed * 1000)
            if expected is None:
                if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("Expected a PNG")
                expected = data
            if data != expected:
                raise ValueError(f"{label}: PNG differs for {len(faces)} triangles")

    # Trace a separate render so memory accounting does not affect the timings.
    for label, render in renderers:
        tracemalloc.start()
        try:
            data = render(points, faces, 192)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        if data != expected:
            raise ValueError(f"{label}: traced render changed PNG bytes")
        print(f"{len(faces):6d} {label:8s} {median(times[label]):8.2f} ms  {peak/2**20:7.2f} MiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/mesh_ops.py")
    args = parser.parse_args()
    renderers = []
    if args.baseline:
        renderers.append(("baseline", runpy.run_path(str(args.baseline))["render_views"]))
    renderers.append(("current", runpy.run_path(str(RENDERER))["render_views"]))
    print("Triangles, version, median of 5 runs, peak traced allocations (192 px per view)")
    for n in (150, 500):
        bench(renderers, *grid(n))
    bench(renderers, *diagonal_box(32))
    bench(renderers, *slanted_box(64))
    if args.baseline:
        print("Identical PNG output for both grids and both boxes")
