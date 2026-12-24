"""Regression for the OBJ inspection path; no external model or CLI required."""
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def obj(points, face):
    return "".join(f"v {x} {y} {z}\n" for x, y, z in points) + f"f {face}\n"


async def exercise(folder):
    params = StdioServerParameters(command=sys.executable,
        args=[str(ROOT / "tools/sculta_mcp.py"), "--output-dir", str(folder)])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        cases = [
            ("concave", [(0,0,0),(1,1,0),(4,0,0),(0,4,0)], "1 2 3 4", None),
            ("concave_reverse", [(0,0,0),(1,1,0),(4,0,0),(0,4,0)], "4 3 2 1", None),
            ("concave_other_corner", [(0,0,0),(1,1,0),(4,0,0),(0,4,0)], "2 3 4 1", None),
            ("convex", [(0,0,0),(2,0,0),(2,3,0),(0,3,0)], "1 2 3 4", 6.),
            ("convex_reverse", [(0,0,0),(2,0,0),(2,3,0),(0,3,0)], "4 3 2 1", 6.),
            ("convex_rotated", [(0,0,0),(2,0,0),(2,3,3),(0,3,3)], "-4 -3 -2 -1", 6*math.sqrt(2)),
            ("concave_rotated", [(0,0,0),(1,1,1),(4,0,0),(0,4,4)], "1 2 3 4", None),
            ("collinear", [(0,0,0),(1,0,0),(2,0,0),(0,2,0)], "1 2 3 4", 2.),
        ]
        failures = []
        for name, points, face, area in cases:
            path = folder / (name + ".obj")
            path.write_text(obj(points, face))
            reply = await client.call_tool("sculta_inspect", dict(filename=path.name))
            if area is None:
                if not reply.isError:
                    failures.append((name, reply.structuredContent["surface_area"]))
                else:
                    assert "convex quads" in str(reply.content), reply.content
            else:
                assert not reply.isError, reply.content
                assert math.isclose(reply.structuredContent["surface_area"], area), reply.structuredContent
            assert path.read_text() == obj(points, face)
        assert not failures, failures
        print("Concave quads rejected; convex, reversed, rotated and collinear quads preserved")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(tmp)))
