"""Time bolt generation, validation and file export through in-process MCP."""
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
        server = FastMCP("Bolt benchmark")
        runpy.run_path(str(path))["register"](server, mcp.make_primitive, mcp.export_component)
        versions.append((path, server))

    # Use the faceted shank area, matching the 96 segments in the mesh.
    diameter, length, outer = 8, 30, 13
    height = .65*diameter
    shaft_area = 96*math.sin(math.tau/96)*diameter**2/8
    volume = math.sqrt(3)/2*outer**2*height + shaft_area*length
    dimensions = (2*outer/math.sqrt(3), outer, length+height)
    for fmt in ("obj", "stl"):
        args = dict(kind="bolt", diameter=diameter, length=length, outer=outer, format=fmt)
        samples = [(path, server, []) for path, server in versions]
        for trial in range(10):
            for path, server, times in (samples if trial % 2 == 0 else samples[::-1]):
                start = perf_counter()
                _, result = await server.call_tool("sculta_fastener", args)
                elapsed = (perf_counter()-start)*1000
                if trial:  # Exclude the warm-up and all read-back checks.
                    times.append(elapsed)
                saved = mcp.sculta_inspect(Path(result["path"]).name, expected_xyz=dimensions)
                if (not saved.solid_check_passed or not saved.dimensions_match
                        or saved.dimensions_xyz != result["dimensions_xyz"]
                        or not math.isclose(saved.volume, volume, rel_tol=1e-6)):
                    raise ValueError(f"Unexpected bolt geometry from {path}")
        for path, _, times in samples:
            print(f"{path}: {fmt} median {median(times):.2f} ms", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous tools/mechanical.py")
    with TemporaryDirectory() as tmp, patch.object(mcp, "OUTPUT", Path(tmp)):
        asyncio.run(benchmark(parser.parse_args().baseline))
