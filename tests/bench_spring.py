"""Measure spring construction alone and with validation and file export."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import gc
from pathlib import Path
import runpy
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import sculta_mcp as mcp


def build(helix, turns, fmt):
    solid = helix(20, 2, 5, turns)
    if fmt == "mesh":
        if solid.num_tri() != 2048*turns + 28:
            raise ValueError("Unexpected spring triangle count")
        return solid
    return Path(mcp.export_component("spring", fmt, solid)["path"])


def snapshot(result, fmt):
    if fmt == "mesh":
        mesh = result.to_mesh64()
        return mesh.vert_properties.tobytes(), mesh.tri_verts.tobytes()
    data = result.read_bytes()
    result.unlink()
    return data


def benchmark(baseline):
    paths = ([baseline] if baseline else []) + [TOOLS/"mechanical.py"]
    versions = [(path, runpy.run_path(str(path))["helix"]) for path in paths]
    for turns in (6, 40):
        for fmt in ("mesh", "obj", "stl"):
            samples = [(path, helix, []) for path, helix in versions]
            expected = None
            for trial in range(10):
                for path, helix, times in (samples if trial % 2 == 0 else samples[::-1]):
                    start = perf_counter()
                    result = build(helix, turns, fmt)
                    elapsed = (perf_counter()-start)*1000
                    if trial:
                        times.append(elapsed)
                    data = snapshot(result, fmt)
                    del result
                    if expected is None:
                        expected = data
                    elif data != expected:
                        raise ValueError(f"Changed {turns}-turn spring {fmt} from {path}")

            # Trace allocations separately to avoid distorting the timings.
            for path, helix, times in samples:
                gc.collect()
                tracemalloc.start()
                try:
                    result = build(helix, turns, fmt)
                    peak = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                if snapshot(result, fmt) != expected:
                    raise ValueError(f"Changed {turns}-turn spring {fmt} from {path}")
                del result
                print(f"{path}: {turns} turns, {fmt} median {median(times):.2f} ms, "
                      f"peak traced {peak/1024**2:.2f} MiB", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous tools/mechanical.py")
    with TemporaryDirectory() as tmp, patch.object(mcp, "OUTPUT", Path(tmp)):
        benchmark(parser.parse_args().baseline)
