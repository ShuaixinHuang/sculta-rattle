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
    for name, x in [("cube.obj", 0), ("distant.obj", 1e12)]:
        with (folder / name).open("w") as stream:
            for p in mesh.vert_properties:
                print("v", p[0]+x, p[1], p[2], file=stream)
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

        # The source coordinates should disappear when mating a part. A
        # small inward offset starts in interference, even after rotation.
        d = 2**-16
        for angle, volume in [(0, 4*d), (45, 2*d*d)]:
            slide = dict(name="slide", filename="distant.obj", mate_to="stop",
                         placement="+x", rotate_deg=[0,0,angle], offset=[-d,0,0])
            parts = [cube("stop", 0), slide]
            static = await client.call_tool("sculta_assemble", dict(parts=parts))
            assert not static.isError, static.content
            assembled = static.structuredContent
            assert math.isclose(assembled["pairs"][0]["overlap_volume"], volume)
            instance = assembled["instances"][1]
            half = math.sqrt(2) if angle else 1
            assert math.isclose(instance["bounds"][0][1], -half)
            assert math.isclose(instance["bounds"][1][1], half)
            # The reported transform is relative to the original OBJ.
            tx, ty, tz = instance["translation"]
            theta = math.radians(angle)
            assert math.isclose(tx, 1+half-d-1e12*math.cos(theta), rel_tol=0, abs_tol=2*math.ulp(1e12))
            assert math.isclose(ty, -1e12*math.sin(theta), rel_tol=0, abs_tol=2*math.ulp(1e12))
            assert tz == 0
            obj = Path(assembled["assembly"]).read_text().split("o slide\n")[1]
            xs = [float(line.split()[1]) for line in obj.splitlines() if line.startswith("v ")]
            assert math.isclose(min(xs), 1-d, rel_tol=0, abs_tol=1e-12)
            motion = (await run(parts=parts, moving="slide", travel=[2*d,0,0], samples=3)).structuredContent
            assert motion["interfering_samples"] == 1
            with Path(motion["csv"]).open() as stream:
                rows = list(csv.DictReader(stream))
            assert [r["status"] for r in rows] == ["interference", "contact", "separate"]
            assert math.isclose(float(rows[0]["overlap_volume"]), volume)

        # Rotate a distant source about the world origin, then cancel the
        # tangential displacement. The radial shift is still -5e-5.
        slide = dict(name="slide", filename="distant.obj",
                     rotate_deg=[0, 0, math.degrees(1e-8)], offset=[-1e12, -10000, 0])
        parts = [slide, cube("left", -2-2.5e-5), cube("right", 2-2.5e-5)]
        static = await client.call_tool("sculta_assemble", dict(parts=parts))
        assert not static.isError, static.content
        assembled = static.structuredContent
        left, right = assembled["pairs"][:2]
        assert left["status"] == "interference" and right["status"] == "separate"
        assert math.isclose(left["overlap_volume"], 1e-4, rel_tol=1e-7)
        # Intersecting the same two files at these placements must give
        # the overlap volume reported by the assembly.
        steps = [dict(op="base", shape="model", filename="cube.obj", translate=parts[1]["offset"]),
                 dict(op="intersection", shape="model", filename=slide["filename"],
                      rotate_deg=slide["rotate_deg"], translate=slide["offset"])]
        common = await client.call_tool("sculta_compose", dict(steps=steps))
        assert not common.isError, common.content
        assert math.isclose(common.structuredContent["volume"], left["overlap_volume"])
        motion = (await run(parts=parts, moving="slide", travel=[1e-4,0,0], samples=2)).structuredContent
        with Path(motion["csv"]).open() as stream:
            rows = list(csv.DictReader(stream))
        assert [r["status"] for r in rows] == ["interference", "separate", "separate", "interference"]

        # sin(30 degrees) is exactly 1/2, so the rotated box is centered
        # on Y=0. Its reported world offset must survive recentering.
        angled = dict(slide, rotate_deg=[0,0,30], offset=[-866025403784.4386, -5e11, 0])
        static = await client.call_tool("sculta_assemble", dict(parts=[angled, cube("stop", 3)]))
        assert not static.isError, static.content
        assembled = static.structuredContent
        assert assembled["instances"][0]["translation"] == angled["offset"]
        obj = Path(assembled["assembly"]).read_text().split("o stop\n")[0]
        ys = [float(line.split()[2]) for line in obj.splitlines() if line.startswith("v ")]
        half = (1+math.sqrt(3))/2
        assert math.isclose(min(ys), -half) and math.isclose(max(ys), half)

        # An offset cancelling a distant parent's position leaves the
        # rotated slide exactly touching the stop at the origin.
        parts = [cube("base", 1e12), cube("stop", 0),
                 dict(cube("slide", -1e12), mate_to="base", placement="+x", rotate_deg=[0,0,45])]
        motion = (await run(parts=parts, moving="slide", samples=2)).structuredContent
        with Path(motion["csv"]).open() as stream:
            assert [r["status"] for r in csv.DictReader(stream) if r["fixed"] == "stop"] == ["contact"]*2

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

        # A radius of 1e12 gives radial displacements of 5e-5 and 2e-4
        # at 1e-8 and 2e-8 radians. Rounding the rotated radius first
        # misses the middle collision and invents a collision at the end.
        for axis, sign in enumerate((1, -1, 1)):
            u, v = (axis+1) % 3, (axis+2) % 3
            pivot, angles = [0.]*3, [0.]*3
            pivot[u] = sign*1e12
            angles[axis] = math.degrees(sign*2e-8)
            middle, end = [0.]*3, [0.]*3
            middle[u], middle[v] = sign*(2+2.5e-5), -10000
            end[u], end[v] = sign*(2+2.25e-4), -20000
            parts = [cube("slide", 0), cube("middle", *middle), cube("end", *end)]
            report = (await run(parts=parts, moving="slide", rotation_deg=angles,
                                pivot=pivot, samples=3)).structuredContent
            assert report["interfering_samples"] == 1
            peak = report["worst_interference"]
            assert peak["sample"] == 1 and peak["second"] == "middle", peak
            assert math.isclose(peak["overlap_volume"], 1e-4, rel_tol=1e-7)
            with Path(report["csv"]).open() as stream:
                rows = list(csv.DictReader(stream))
            assert [r["status"] for r in rows] == ["separate"]*2 + ["interference"] + ["separate"]*3

        # At sample 15, 624*15/26 is exactly one revolution. Computing the
        # fraction first shifts the cube almost 0.001 along the tangent.
        for sign in (-1, 1):
            parts = [cube("slide", 0), cube("stop", 0, sign*2.0005)]
            report = (await run(parts=parts, moving="slide", pivot=[1e12, 0, 0],
                                rotation_deg=[0, 0, sign*624], samples=27)).structuredContent
            assert report["interfering_samples"] == 0 and "png" not in report
            with Path(report["csv"]).open() as stream:
                assert list(csv.DictReader(stream))[15]["status"] == "separate"

        # A long linear stroke centers the slide at zero at sample 7.
        # Rounding 7/10 first can put it against the wrong stop.
        parts = [cube("slide", -4.9e11), cube("right", 2-2.5e-5), cube("left", -2-2.5e-5)]
        report = (await run(parts=parts, moving="slide", travel=[7e11, 0, 0],
                            samples=11)).structuredContent
        peak = report["worst_interference"]
        assert peak["sample"] == 7 and peak["second"] == "right"
        assert math.isclose(peak["overlap_volume"], 1e-4)

        # Apply X, Y, Z in order. The Z shift from the pivot is exactly
        # -1e12*cos(60 degrees), cancelled by travel. Only the nearer stop
        # cuts the rotated cube, in a triangular prism of depth 2e-5.
        half = (1 + math.sqrt(3))/2
        depth = 2e-5
        parts = [cube("slide", 0), cube("near", 0, 0, 1+half-depth),
                 cube("far", 0, 0, 1+half+depth)]
        report = (await run(parts=parts, moving="slide", pivot=[0, 1e12, 0],
                            rotation_deg=[90, 60, 90], travel=[0, -133974596215.56136, 5e11],
                            samples=2)).structuredContent
        peak = report["worst_interference"]
        assert peak["sample"] == 1 and peak["second"] == "near"
        assert math.isclose(peak["overlap_volume"], 4*depth**2/math.sqrt(3), rel_tol=1e-7)
        with Path(report["csv"]).open() as stream:
            assert [r["status"] for r in csv.DictReader(stream)] == [
                "separate", "separate", "interference", "separate"]

        # A part centered on the distant pivot keeps its full local shape
        # when the final travel brings it back to the origin.
        parts = [dict(name="slide", filename="distant.obj"), cube("stop", 1+math.sqrt(2)-d)]
        report = (await run(parts=parts, moving="slide", pivot=[1e12, 0, 0],
                            rotation_deg=[0, 0, 45], travel=[-1e12, 0, 0],
                            samples=2)).structuredContent
        peak = report["worst_interference"]
        assert peak["sample"] == 1 and math.isclose(peak["overlap_volume"], 2*d*d, rel_tol=1e-7)

        before = set(folder.iterdir())
        for change in [dict(moving="unknown"), dict(samples=1), dict(samples=302)]:
            assert (await client.call_tool(tool, dict(args, **change))).isError
        assert set(folder.iterdir()) == before


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(exercise(Path(tmp)))
