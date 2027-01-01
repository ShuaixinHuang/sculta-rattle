"""Measure bearing generation, validation and file export through in-process MCP."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import asyncio
import math
from pathlib import Path
import runpy
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from mcp.server.fastmcp import FastMCP

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import sculta_mcp as mcp


async def benchmark(baseline):
    versions = []
    for path in ([baseline] if baseline else []) + [TOOLS/"mechanical.py"]:
        server = FastMCP("Bearing benchmark")
        runpy.run_path(str(path))["register"](server, mcp.make_primitive, mcp.export_component)
        versions.append((path, server))

    for balls in (8, 48):
        for fmt in ("obj", "stl"):
            args = dict(outer=32, bore=12, width=10, balls=balls, format=fmt)
            samples = [(path, server, []) for path, server in versions]
            volume = None
            for trial in range(10):
                for path, server, times in (samples if trial % 2 == 0 else samples[::-1]):
                    start = perf_counter()
                    _, model = await server.call_tool("sculta_bearing", args)
                    elapsed = (perf_counter()-start)*1000
                    if trial:
                        times.append(elapsed)

                    # Read the actual export outside the timed region.
                    solid = mcp.validate_mesh(*mcp.read_model(Path(model["path"]).name))
                    shells = sorted(p.genus() for p in solid.decompose())
                    if volume is None:
                        volume = model["volume"]
                    if (shells != [0]*balls+[1, 1] or model["ball_count"] != balls
                            or model["dimensions_xyz"] != [32, 32, 10]
                            or not math.isclose(solid.volume(), volume, rel_tol=1e-6)):
                        raise ValueError(f"Unexpected bearing geometry from {path}")
            for path, _, times in samples:
                print(f"{path}: {balls} balls, {fmt} median {median(times):.2f} ms", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous tools/mechanical.py")
    with TemporaryDirectory() as tmp, patch.object(mcp, "OUTPUT", Path(tmp)):
        asyncio.run(benchmark(parser.parse_args().baseline))
