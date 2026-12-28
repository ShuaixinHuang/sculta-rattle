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
        square = [(0,0,0), (2,0,0), (2,2,0), (0,2,0)]
        cases = [
            ("concave", [(0,0,0),(1,1,0),(4,0,0),(0,4,0)], "1 2 3 4", None),
            ("concave_reverse", [(0,0,0),(1,1,0),(4,0,0),(0,4,0)], "4 3 2 1", None),
            ("concave_other_corner", [(0,0,0),(1,1,0),(4,0,0),(0,4,0)], "2 3 4 1", None),
            ("convex", [(0,0,0),(2,0,0),(2,3,0),(0,3,0)], "1 2 3 4", 6.),
            ("convex_reverse", [(0,0,0),(2,0,0),(2,3,0),(0,3,0)], "4 3 2 1", 6.),
            ("convex_rotated", [(0,0,0),(2,0,0),(2,3,3),(0,3,3)], "-4 -3 -2 -1", 6*math.sqrt(2)),
            ("concave_rotated", [(0,0,0),(1,1,1),(4,0,0),(0,4,4)], "1 2 3 4", None),
            # The two lobes of a symmetric bow tie cancel in the summed normal.
            ("crossed", square, "1 3 4 2", None),
            ("crossed_reverse", square, "2 4 3 1", None),
            ("crossed_shifted", square, "3 4 2 1", None),
            ("crossed_tilted", [(x,y,x+y) for x,y,_ in square], "-4 -2 -1 -3", None),
            ("crossed_small", [(x*1e-9,y*1e-9,0) for x,y,_ in square], "1 3 4 2", None),
            ("crossed_unequal", [(0,0,0),(2,2,0),(0,2,0),(3,0,0)], "1 2 3 4", None),
            ("nonplanar", [(0,0,0),(2,2,0),(0,2,0),(2,0,1)], "1 2 3 4", 2+math.sqrt(5)),
            ("repeated_first", square, "1 2 1 4", 0.),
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
        # Both inputs have paired edges but consist of two opposite copies
        # of the same triangle. Inspection must still return measurements.
        for name, face in (("repeated_second", "1 2 3 2"), ("opposite", "1 2 3\nf 3 2 1")):
            path = folder / (name + ".obj")
            path.write_text(obj(square, face))
            reply = await client.call_tool("sculta_inspect", dict(filename=path.name))
            assert not reply.isError, reply.content
            report = reply.structuredContent
            assert report["dimensions_xyz"] == [2, 2, 0] and report["surface_area"] == 4
            assert report["volume"] is None and not report["solid_check_passed"]
            assert report["issues"] == ["invalid_solid_or_nonpositive_volume"]
            assert path.read_text() == obj(square, face)
        print("Concave and crossed quads rejected, convex and degenerate cases preserved")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(tmp)))
