"""Time repeated cylinder-based builds through in-process MCP, including file writes."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import asyncio
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import sculta_mcp as mcp


async def benchmark(baseline, cold):
    # Use the same compiled CLI and helper modules for both server versions.
    versions = []
    if baseline:
        spec = spec_from_file_location("previous_mcp", baseline)
        previous = module_from_spec(spec)
        spec.loader.exec_module(previous)
        previous.CLI = mcp.CLI
        previous.OUTPUT = mcp.OUTPUT
        versions.append((baseline, previous))
    versions.append((TOOLS/"sculta_mcp.py", mcp))

    steps = [
        dict(op="base", shape="cylinder", dimensions=[40,8]),
        dict(op="union", shape="cylinder", dimensions=[18,12], translate=[0,0,9]),
        dict(op="difference", shape="cylinder", dimensions=[8,24], translate=[0,0,5]),
        dict(op="difference", shape="cylinder", dimensions=[3,12], translate=[30,0,0], copies=6),
    ]
    for name, args in [
        ("compose", dict(steps=steps)),
        ("flange", dict(outer=80, bore=20, thickness=8, bolt_circle=60, hole_diameter=6, holes=6)),
        ("gear", dict(teeth=24, module=2, width=8, bore=10)),
    ]:
        for fmt in ("obj", "stl"):
            samples = [(path, module, []) for path, module in versions]
            expected = None
            for trial in range(10):
                for path, module, times in (samples if trial % 2 == 0 else samples[::-1]):
                    if cold and hasattr(module, "_unit_cylinder"):
                        module._unit_cylinder.cache_clear()
                    start = perf_counter()
                    _, model = await module.server.call_tool("sculta_"+name, dict(args, format=fmt))
                    elapsed = (perf_counter()-start)*1000
                    if trial:
                        times.append(elapsed)
                    # Compare the actual export and metadata outside the timed interval.
                    output = Path(model.pop("path"))
                    snapshot = output.read_bytes(), model
                    output.unlink()
                    if expected is None:
                        expected = snapshot
                    elif snapshot != expected:
                        raise ValueError(f"Changed {name} {fmt} export from {path}")
            for path, _, times in samples:
                print(f"{path}: {name} {fmt} median {median(times):.2f} ms", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous tools/sculta_mcp.py")
    parser.add_argument("--cold", action="store_true", help="Clear the cylinder cache before each call")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, patch.object(mcp, "OUTPUT", Path(tmp)):
        asyncio.run(benchmark(args.baseline, args.cold))
