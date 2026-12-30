"""Exercise assembly motion over stdio without a compiled CLI."""
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import base64
import csv
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import manifold3d as md
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image


async def exercise(folder):
    tool = "sculta_assembly_motion"
    server = Path(__file__).resolve().parents[1] / "tools/sculta_mcp.py"
    params = StdioServerParameters(command=sys.executable, args=[str(server), "--output-dir", str(folder)])
    mesh = md.Manifold.cube((2, 2, 2), center=True).to_mesh64()
    with (folder / "cube.obj").open("w") as stream:
        for p in mesh.vert_properties:
            print("v", *p, file=stream)
        for face in mesh.tri_verts:
            print("f", *(face+1), file=stream)

    def cube(name, x, y=0, z=0):
        return dict(name=name, filename="cube.obj", offset=[x, y, z])

    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def run(**kwargs):
            reply = await client.call_tool(tool, kwargs)
            assert not reply.isError, reply.content
            return reply

        args = dict(parts=[cube("slide", -4), cube("stop", 0), cube("far", 30)],
                    moving="slide", travel=[8, 0, 0], samples=9)
        reply = await run(**args)
        report = reply.structuredContent
        assert report["interfering_samples"] == 3
        assert report["first_interference"]["sample"] == 3
        peak = report["worst_interference"]
        assert peak["sample"] == 4 and peak["second"] == "stop"
        assert math.isclose(peak["overlap_volume"], 8)
        assert peak["bounds"] == [[-1]*3, [1]*3]
        png = Path(report["png"])
        assert png.read_bytes() == base64.b64decode(reply.content[1].data)
        with Image.open(png) as image:
            assert image.getpixel((180, 202)) == (255, 64, 77)
            for i, color in enumerate([(100, 116, 139), (56, 189, 248), (255, 64, 77)]):
                assert image.getpixel((360*i+18, 394)) == color
        with Path(report["csv"]).open() as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 18 and rows[-1]["fraction"] == "1.0"
        assert rows[4]["status"] == "contact" and rows[12]["status"] == "contact"
        assert all(row["status"] == "separate" for row in rows[1::2])

        # The last sample overlaps by half a unit, even far from the origin.
        # Only the reported world bounds should move with the assembly.
        previews = []
        for origin in (0., 1e12-4, -1e12+4):
            parts = [cube("slide", origin-2.5, origin, origin), cube("stop", origin, origin, origin)]
            reply = await run(parts=parts, moving="slide", travel=[1, 0, 0], samples=3)
            shifted = reply.structuredContent
            assert shifted["interfering_samples"] == 1
            peak = shifted["worst_interference"]
            assert peak["sample"] == 2 and math.isclose(peak["overlap_volume"], 2)
            assert peak["bounds"] == [[origin-1]*3, [origin-.5, origin+1, origin+1]]
            with Path(shifted["csv"]).open() as stream:
                rows = list(csv.DictReader(stream))
            assert [r["status"] for r in rows] == ["separate", "contact", "interference"]
            assert math.isclose(float(rows[2]["overlap_volume"]), 2)
            with Image.open(shifted["png"]) as image:
                assert image.getpixel((180, 202)) == (255, 64, 77)
                previews.append(image.tobytes())
        assert previews[0] == previews[1] == previews[2]

        # Sampling only endpoints misses the pass-through.
        clear = (await run(**dict(args, samples=2))).structuredContent
        assert clear["first_interference"] is None and clear["worst_interference"] is None
        assert clear["interfering_samples"] == 0 and "png" not in clear
        turn = await run(parts=[cube("arm", 5), cube("stop", 1, 4)], moving="arm",
                         pivot=[1, 0, 0], rotation_deg=[0, 0, 180], samples=3)
        assert turn.structuredContent["worst_interference"]["sample"] == 1

        # Moving the pivot along the rotation axis must not swallow a short
        # axial stroke. The slide enters the upper stop and leaves the lower.
        parts = [cube("slide", 0), cube("upper", 0, 0, 2), cube("lower", 0, 0, -2)]
        for z in (0, 1e12, -1e12):
            reply = await run(parts=parts, moving="slide", pivot=[0, 0, z],
                              rotation_deg=[0, 0, 180], travel=[0, 0, 1e-5], samples=3)
            report = reply.structuredContent
            assert report["interfering_samples"] == 2
            assert report["first_interference"]["sample"] == 1
            peak = report["worst_interference"]
            assert peak["sample"] == 2 and peak["second"] == "upper"
            assert math.isclose(peak["overlap_volume"], 4e-5)
            with Path(report["csv"]).open() as stream:
                rows = list(csv.DictReader(stream))
            assert [r["status"] for r in rows[::2]] == ["contact", "interference", "interference"]
            assert [r["status"] for r in rows[1::2]] == ["contact", "separate", "separate"]
            assert math.isclose(float(rows[2]["overlap_volume"]), 2e-5)
            assert math.isclose(float(rows[4]["overlap_volume"]), 4e-5)

        # A quarter turn sends the center to (px + py, py - px, 0).
        # The large opposing travel leaves exactly (d, d, 0).
        d = 2**-16
        reply = await run(parts=[cube("slide", 0), cube("stop", 2)], moving="slide",
                          rotation_deg=[0, 0, 90], pivot=[7e11, 1e11+d, 0],
                          travel=[-8e11, 6e11, 0], samples=2)
        peak = reply.structuredContent["worst_interference"]
        assert peak["sample"] == 1 and math.isclose(peak["overlap_volume"], 2*d*(2-d))
        assert peak["bounds"] == [[1, -1+d, -1], [1+d, 1, 1]]

        before = set(folder.iterdir())
        for change in [dict(moving="unknown"), dict(samples=1), dict(samples=302)]:
            assert (await client.call_tool(tool, dict(args, **change))).isError
        assert set(folder.iterdir()) == before


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(tmp)))
