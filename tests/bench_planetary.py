"""Time planetary overlap scans with CSV output over MCP stdio."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import asyncio
from contextlib import AsyncExitStack
import csv
import math
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parents[1] / "tools" / "sculta_mcp.py"


def read_pairs(reply, count):
    if reply.isError:
        raise ValueError(reply.content)
    with Path(reply.structuredContent["csv_path"]).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 12*count*2:
        raise ValueError("Expected two pairs per planet per frame")
    volumes = [float(row.pop("overlap_volume")) for row in rows]
    return rows, volumes


async def benchmark(folder, baseline):
    servers = [baseline.resolve(), SERVER] if baseline else [SERVER]
    clients = []
    async with AsyncExitStack() as stack:
        for path in servers:
            params = StdioServerParameters(command=sys.executable,
                args=[str(path), "--output-dir", str(folder)])
            streams = await stack.enter_async_context(stdio_client(params))
            client = await stack.enter_async_context(ClientSession(*streams))
            await client.initialize()
            clients.append(client)

        # One, two, three and one distinct tooth phases respectively.
        for sun, planet, count, error in [(24,18,3,10), (22,18,4,5), (22,20,3,5), (60,36,6,5)]:
            args = dict(module=1, width=6, sun_teeth=sun, planet_teeth=planet, planets=count,
                        phase_error_deg=error, rpm=21, seconds=1, fps=12, video=False, export_csv=True)
            times = [[] for _ in clients]
            expected = None
            for trial in range(6):
                order = range(len(clients))
                for i in (order if trial % 2 == 0 else reversed(order)):
                    start = perf_counter()
                    reply = await clients[i].call_tool("sculta_planetary_motion", args)
                    elapsed = (perf_counter() - start) * 1000
                    if trial:  # Exclude the warm-up.
                        times[i].append(elapsed)
                    rows, volumes = read_pairs(reply, count)
                    if expected is None:
                        expected = rows, volumes
                    elif rows != expected[0] or not all(
                            math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-10)
                            for a, b in zip(volumes, expected[1])):
                        raise ValueError(f"Pair results differ for {sun}/{planet}/{count}")
            for path, samples in zip(servers, times):
                print(f"{sun}/{planet}, {count} planets, {path}: median {median(samples):.2f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous checkout's tools/sculta_mcp.py")
    with TemporaryDirectory() as tmp:
        asyncio.run(benchmark(Path(tmp), parser.parse_args().baseline))
