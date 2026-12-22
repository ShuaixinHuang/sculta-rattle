"""Time one initial inspection and six tolerance changes over MCP stdio."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import asyncio
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def measure(server, model):
    params = StdioServerParameters(command=sys.executable,
        args=[str(server), "--output-dir", str(model.parent)])
    reports, times = [], []
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        await client.list_tools()
        for tolerance in (0, 0.1, 0.25, 0.125, 0.5, 0.2, 0.3):
            args = dict(filename=model.name, expected_xyz=[20, 20, 4.25], tolerance=tolerance)
            start = perf_counter()
            reply = await client.call_tool("sculta_inspect", args)
            times.append((perf_counter() - start) * 1000)
            report = reply.structuredContent
            if (reply.isError or not report["solid_check_passed"] or report["triangles"] != 262144
                    or report["dimensions_match"] != (tolerance >= 0.25)):
                raise ValueError(reply.content)
            reports.append(report)
    print(f"{server}: first {times[0]:.2f} ms, repeat median {median(times[1:]):.2f} ms, "
          f"all seven {sum(times):.2f} ms")
    return reports


async def benchmark(folder, baseline):
    cli = ROOT / "build" / ("sculta-rattle.exe" if sys.platform == "win32" else "sculta-rattle")
    model = folder / "torus.obj"
    model.write_bytes(subprocess.check_output([str(cli), "torus", "8", "2", "512", "256"]))
    before = await measure(baseline.resolve(), model) if baseline else None
    after = await measure(ROOT / "tools" / "sculta_mcp.py", model)
    if before is not None and before != after:
        raise ValueError("Inspection results differ between servers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/sculta_mcp.py")
    with TemporaryDirectory() as tmp:
        asyncio.run(benchmark(Path(tmp), parser.parse_args().baseline))
