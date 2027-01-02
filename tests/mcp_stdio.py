"""Run the actual compiled CLI through the official MCP stdio client."""
import asyncio
import csv
import math
import struct
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "box": dict(width=40, depth=24, height=12),
    "frustum": dict(base_x=3, base_y=4, top_x=1, top_y=2, height=4),
    "cylinder": dict(radius=10, height=8),
    "pipe": dict(outer_radius=12, inner_radius=9, height=30),
    "cone": dict(base_radius=3, top_radius=0, height=4),
    "sphere": dict(radius=3),
    "torus": dict(major_radius=8, minor_radius=2),
    "revolve": dict(profile=[[8,-12],[10,0],[6,12]]),
}


def check_cylinder_reuse(folder):
    from unittest.mock import patch

    sys.path.insert(0, str(ROOT / "tools"))
    import sculta_mcp as mcp

    # Keep the compiled CLI as the reference for both the coordinates and
    # the triangulation, including odd segment counts and fractional sizes.
    direct = mcp.geometry
    with patch.object(mcp, "geometry", wraps=direct) as calls:
        for segments in (7, 48, 96, 256):
            for radius, height in ((3.125, 1.75), (math.pi, 13), (.0002, 10), (3.125, 1.75)):
                vertices, faces, _ = direct("cylinder", radius, height, segments)
                expected = mcp.from_mesh(*mcp.arrays(vertices, faces)).to_mesh64()
                actual = mcp.make_primitive("cylinder", (radius, height), segments).to_mesh64()
                assert actual.vert_properties.tobytes() == expected.vert_properties.tobytes()
                assert actual.tri_verts.tobytes() == expected.tri_verts.tobytes()
        assert calls.call_count == 4, calls.call_args_list

    # Warm entries must never hide invalid dimensions or a missing CLI.
    for dims in ((0, 1), (1e-9, 2), (1, 0), (1, 1e-9)):
        try:
            mcp.make_primitive("cylinder", dims, 96)
        except ValueError as exc:
            assert "Invalid cylinder" in str(exc)
        else:
            raise AssertionError(dims)
    # A rebuild at the same path must replace the cached geometry. Use
    # a temporary stand-in for the file metadata and the real unit mesh.
    unit = direct("cylinder", 1, 2, 96)
    binary = folder / "test-cli"
    with patch.object(mcp, "CLI", binary):
        with patch.object(mcp, "geometry", return_value=unit) as calls:
            for data in (b"first", b"rebuilt"):
                binary.write_bytes(data)
                mcp.make_primitive("cylinder", (1, 2), 96)
                mcp.make_primitive("cylinder", (3, 4), 96)
            assert calls.call_count == 2
        binary.unlink()
        try:
            mcp.make_primitive("cylinder", (1, 2), 96)
        except ValueError as exc:
            assert "Build Sculta" in str(exc)
        else:
            raise AssertionError("Reused cylinder after removing the CLI")


async def exercise(folder):
    params = StdioServerParameters(command=sys.executable,
        args=[str(ROOT / "tools/sculta_mcp.py"), "--output-dir", str(folder)])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {"sculta_"+k for k in CASES} <= {tool.name for tool in tools}
        assert "sculta_inspect" in {tool.name for tool in tools}

        async def inspect(name, **kwargs):
            reply = await client.call_tool("sculta_inspect", dict(filename=name, **kwargs))
            assert not reply.isError, reply.content
            return reply.structuredContent

        seen = set()
        for key, args in CASES.items():
            for fmt in ["obj", "stl"]:
                reply = await client.call_tool("sculta_"+key, dict(args, format=fmt))
                assert not reply.isError, reply.content
                meta = reply.structuredContent
                path = Path(meta["path"])
                assert path.parent == folder and path not in seen
                seen.add(path)
                data = path.read_bytes()
                assert len(data) == meta["bytes"]
                if key == "box":
                    assert meta["dimensions_xyz"] == [40,24,12]
                    report = await inspect(path.name, expected_xyz=[40,24,12])
                    assert report["solid_check_passed"] and report["dimensions_match"]
                    assert math.isclose(report["volume"], 11520)
                    assert math.isclose(report["surface_area"], 3456)
                    off = await inspect(path.name, expected_xyz=[40,24,12.25], tolerance=0.1)
                    assert not off["dimensions_match"] and off["deviation_xyz"] == [0,0,-0.25]
                if fmt == "obj":
                    assert data.startswith(b"v ") and data.count(b"\nf ") == meta["faces"]
                else:
                    count, = struct.unpack_from("<I", data, 80)
                    assert count == meta["triangles"] and len(data)==84+50*count
        duplicate = await client.call_tool("sculta_box", CASES["box"])
        assert Path(duplicate.structuredContent["path"]) not in seen
        for key, changes in [("box", {"width":-1}), ("pipe", {"inner_radius":14}),
                             ("sphere", {"format":"../bad"}), ("revolve", {"profile":[[1,1],[2,0]]})]:
            bad = await client.call_tool("sculta_"+key, dict(CASES[key], **changes))
            assert bad.isError
        assert len(list(folder.iterdir())) == 17
        print("8 MCP tools, 16 exports, unique paths and 4 invalid inputs passed")
        flange = [
            dict(op="base", shape="cylinder", dimensions=[40,8]),
            dict(op="union", shape="cylinder", dimensions=[18,12], translate=[0,0,9]),
            dict(op="difference", shape="cylinder", dimensions=[8,24], translate=[0,0,5]),
            dict(op="difference", shape="cylinder", dimensions=[3,12], translate=[30,0,0], copies=6),
        ]
        async def compose(steps, fmt="obj"):
            reply = await client.call_tool("sculta_compose", dict(steps=steps,format=fmt))
            assert not reply.isError, reply.content
            return reply.structuredContent

        # Translation can change an STL dimension without collapsing any vertex.
        small = dict(width=0.1, depth=0.2, height=0.3, format="stl")
        primitive = (await client.call_tool("sculta_box", small)).structuredContent
        measured = await inspect(Path(primitive["path"]).name)
        assert primitive["dimensions_xyz"] == measured["dimensions_xyz"]
        shifted = await compose([dict(op="base", shape="box", dimensions=[0.1,0.2,0.3],
                                      translate=[1000000,0,0])], "stl")
        measured = await inspect(Path(shifted["path"]).name)
        assert shifted["dimensions_xyz"] == measured["dimensions_xyz"]
        assert math.isclose(shifted["volume"], measured["volume"])
        # Measure the stored vertices, including float32 rounding for STL.
        for fmt, center, side, written in [("obj", -1e12, 2**-12, 2**-12),
                                           ("stl", 1e7, 2.6, 2)]:
            cube = await compose([dict(op="base", shape="box", dimensions=[side]*3,
                                       translate=[center]*3)], fmt)
            measured = await inspect(Path(cube["path"]).name)
            assert measured["bounds_min"] == [center-written/2]*3
            assert measured["dimensions_xyz"] == [written]*3
            assert math.isclose(cube["volume"], written**3, rel_tol=1e-12)
            assert math.isclose(cube["volume"], measured["volume"], rel_tol=1e-12)
        # Neither cube is near the common origin. Check both the Boolean
        # result and the volume recomputed from the exported OBJ vertices.
        side = 2**-12
        pair = await compose([dict(op=op, shape="box", dimensions=[side]*3, translate=[x]*3)
                              for op, x in (("base", -1e12), ("union", 1e12))])
        measured = await inspect(Path(pair["path"]).name)
        assert math.isclose(pair["volume"], 2*side**3, rel_tol=1e-12)
        assert math.isclose(measured["volume"], 2*side**3, rel_tol=1e-12)
        meta = await compose(flange)
        area = 32*math.sin(math.tau/64)
        expected = area*(40**2*8 + 18**2*11 - 8**2*19 - 6*3**2*8)
        assert math.isclose(meta["volume"],expected,rel_tol=1e-8)
        source = Path(meta["path"])
        original = source.read_bytes()
        base = dict(op="base",shape="model",filename=source.name)
        clipped = await compose([base,dict(op="intersection",shape="box",dimensions=[100,100,6])],"stl")
        assert math.isclose(clipped["volume"],area*6*(40**2-8**2-6*9),rel_tol=1e-8)
        scaled = await compose([dict(base,filename=Path(clipped["path"]).name,
                                     scale=[1,1,2],rotate_deg=[90,0,0])])
        assert math.isclose(scaled["volume"],clipped["volume"]*2,rel_tol=1e-5)
        report = await inspect(source.name)
        assert math.isclose(report["volume"], meta["volume"], rel_tol=1e-8)
        assert source.read_bytes()==original

        sample = folder / "sample.obj"
        # A UTF-8 signature must not hide the first vertex from the OBJ reader.
        sample.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8-sig")
        check = await inspect(sample.name)
        assert check["vertices"] == 3 and check["surface_area"] == 0.5
        assert check["dimensions_xyz"] == [1, 1, 0]
        prefix = "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\nv 99 99 99\n"
        for faces, key, expected_count in [
            ("f 1 2 3", "boundary_edges", 3),
            ("f 1 2 3\nf 1 2 4", "winding_conflicts", 1),
            ("f 1 2 3\nf 1 2 4\nf 2 1 3", "nonmanifold_edges", 1),
            ("f 1 1 3", "degenerate_triangles", 1),
        ]:
            sample.write_text(prefix + faces)
            check = await inspect(sample.name)
            assert check[key] == expected_count and check["volume"] is None
            assert check["unused_vertices"] >= 1 and max(check["dimensions_xyz"]) == 1
        for name in ["../sample.obj", "model.txt"]:
            assert (await client.call_tool("sculta_inspect", dict(filename=name))).isError
        print("Mesh inspection, dimension tolerances and damaged mesh diagnostics passed")
        count = len(list(folder.iterdir()))
        for bad_steps in [[dict(base,filename="../bad.obj")], [flange[1]],
                          [flange[0],dict(flange[0],op="difference")]]:
            reply = await client.call_tool("sculta_compose",dict(steps=bad_steps))
            assert reply.isError
        assert len(list(folder.iterdir()))==count
        print("Flange volume, six holes, OBJ/STL edits and rejected operations passed")
        plate = dict(op="base",shape="box",dimensions=[60,40,6])
        def cut(shape, dimensions, **kw):
            return dict(op="difference",shape=shape,dimensions=dimensions,translate=[0,0,3],**kw)

        for feature, removed in [
            (cut("hole",[2,3],copies=3,pitch=[8,0,0]), 36*area),
            (cut("counterbore",[2,8,4,2]), (4*4+16*2)*area),
            (cut("countersink",[2,8,4,2]), (4*4+28*2/3)*area),
            (cut("slot",[14,4,2]), 2*(40+4*area)),
            (cut("outline",[1],contours=[[[-4,-4],[4,-4],[4,4],[-4,4]],
                                          [[-2,-2],[2,-2],[2,2],[-2,2]]]),48),
        ]:
            part = await compose([plate,feature])
            assert math.isclose(part["volume"],14400-removed,abs_tol=1e-6), feature
        plain = await compose([plate],"stl")
        stock = dict(base,filename=Path(plain["path"]).name)
        label = cut("text",[6,1],text="A08")
        engraved = await compose([stock,label])
        raised = await compose([stock,dict(label,op="union")])
        assert engraved["volume"] < 14400 < raised["volume"]
        assert math.isclose(raised["volume"]+engraved["volume"],28800,abs_tol=1e-5)
        assert raised["dimensions_xyz"] == [60,40,7]
        line = cut("stroke",[1],path=[[-6,0,0],[0,3,0],[6,0,0]],segments=24)
        groove = await compose([stock,line])
        assert 14370 < groove["volume"] < 14390
        for invalid in [cut("hole",[1,2],pitch=[1,0,0]),cut("counterbore",[3,2,2,1]),
                        dict(label,translate=[0,0,20]),dict(label,op="union",translate=[0,0,20]),
                        dict(line,path=[[0,0,0],[0,0,0]])]:
            assert (await client.call_tool("sculta_compose",dict(steps=[plate,invalid]))).isError
        print("Machining, linear arrays, engraving, embossing and ball strokes passed")
        from PIL import Image
        Image.new("L",(12,8),255).save(folder/"white.png")
        relief = await compose([dict(op="base",shape="heightmap",filename="white.png",
                                     dimensions=[30,20,2,1])])
        assert relief["dimensions_xyz"] == [30,20,3]
        assert math.isclose(relief["volume"],1800)
        Image.new("L",(8,8),0).save(folder/"black.jpg")
        dark = await compose([dict(op="base",shape="heightmap",filename="black.jpg",
                                   dimensions=[30,20,2,1])])
        assert math.isclose(dark["volume"],1200)
        # EXIF 6 displays the top-left pixel at the top right.
        marked = Image.new("L", (4, 3), 0)
        marked.putpixel((0, 0), 255)
        exif = Image.Exif()
        exif[274] = 6
        marked.save(folder/"oriented.png", exif=exif)
        oriented = await compose([dict(op="base", shape="heightmap", filename="oriented.png",
                                       dimensions=[30,20,2,1])])
        vertices = [tuple(map(float, line.split()[1:]))
                    for line in Path(oriented["path"]).read_text().splitlines() if line.startswith("v ")]
        assert max(vertices, key=lambda p: p[2]) == (15, 10, 3)
        await check_heightmap_png(folder, compose)
        for shape in ["round_box","chamfer_box"]:
            stock = await compose([dict(op="base",shape=shape,dimensions=[60,40,6,1])])
            assert stock["dimensions_xyz"] == [60,40,6]
            assert 14000 < stock["volume"] < 14400
        cylinder = dict(op="base",shape="cylinder",dimensions=[20,16])
        for op in ["difference","union"]:
            wrapped = await compose([cylinder,dict(op=op,shape="text",text="A8",
                                                   dimensions=[5,1],wrap_radius=20)])
            assert (wrapped["volume"] > 6400*area) == (op=="union")
            report = await client.call_tool("sculta_inspect",dict(filename=Path(wrapped["path"]).name))
            assert not report.isError and not report.structuredContent["issues"],report.content

        design = dict(steps=[plate,cut("hole",[2,7])],values={"thickness":6},bindings=[
            dict(step=0,field="dimensions",index=2,parameter="thickness"),
            dict(step=1,field="translate",index=2,parameter="thickness",factor=0.5),
            dict(step=1,field="dimensions",index=1,parameter="thickness",offset=1)])
        initial = await client.call_tool("sculta_parametric",dict(design=design))
        assert not initial.isError, initial.content
        recipe = initial.structuredContent["recipe"]
        original = (folder/recipe).read_bytes()
        changed = await client.call_tool("sculta_parametric",dict(design=recipe,changes={"thickness":10}))
        assert not changed.isError,changed.content
        assert math.isclose(changed.structuredContent["volume"],10*(60*40-4*area))
        assert (folder/recipe).read_bytes()==original and changed.structuredContent["recipe"]!=recipe
        for args in [dict(design=recipe,changes={"missing":9}),dict(design="../"+recipe),
                     dict(design=recipe,changes={"thickness":-2})]:
            assert (await client.call_tool("sculta_parametric",args)).isError
        await check_parametric_precision(client, folder, inspect)
        print("Parameter rebuild, edge profiles, cylinder wrapping and raster relief passed")
        import base64
        from io import BytesIO
        assert {"sculta_repair", "sculta_simplify", "sculta_render"} <= {t.name for t in tools}

        async def invoke(tool, **kwargs):
            reply = await client.call_tool("sculta_"+tool, kwargs)
            assert not reply.isError, reply.content
            return reply

        broken = folder / "broken.obj"
        raw = prefix + "f 1 2 3\nf 1 2 4\nf 1 3 4\nf 1 2 4\nf 1 1 2\n"
        broken.write_text(raw)
        before = set(folder.iterdir())
        rejected = await client.call_tool("sculta_repair", dict(filename=broken.name))
        assert rejected.isError and set(folder.iterdir()) == before
        fixed = (await invoke("repair", filename=broken.name, fill_small_holes=True,
                              format="stl")).structuredContent
        assert fixed["added_patch_triangles"] == 1
        assert math.isclose(fixed["volume"], 1/6)
        assert (await inspect(Path(fixed["path"]).name))["solid_check_passed"]
        assert broken.read_text() == raw
        sphere = (await invoke("sphere", radius=5)).structuredContent
        sphere_name = Path(sphere["path"]).name
        reduced = (await invoke("simplify", filename=sphere_name, target_triangles=1500)).structuredContent
        assert 4 <= reduced["triangles"] < sphere["triangles"]
        assert reduced["relative_volume_change"] <= .02
        assert (await inspect(Path(reduced["path"]).name))["solid_check_passed"]
        # Large world coordinates can distort individual vertices even when
        # the total volume stays within tolerance. Check the saved surface.
        center = [1e12, -1e12, 1e12]
        far = await compose([dict(op="base", shape="sphere", dimensions=[5],
                                  segments=64, translate=center)])
        far_path = Path(far["path"])
        with far_path.open("a") as stream:
            stream.write("v 0 0 0\n")  # An unused vertex must not affect the reduction.
        lod = (await invoke("simplify", filename=far_path.name, target_triangles=1500)).structuredContent
        saved = Path(lod["path"])
        report = await inspect(saved.name)
        assert report["solid_check_passed"] and report["triangles"] < far["triangles"]
        assert math.isclose(lod["volume"], report["volume"])
        assert lod["relative_volume_change"] < .005
        with saved.open() as stream:
            for line in stream:
                if line.startswith("v "):
                    assert abs(math.dist(center, map(float, line.split()[1:])) - 5) < .03
        before = set(folder.iterdir())
        rejected = await client.call_tool("sculta_simplify", dict(
            filename=far_path.name, target_triangles=1500, format="stl"))
        assert rejected.isError and "STL precision" in str(rejected.content)
        assert set(folder.iterdir()) == before
        rejected = await client.call_tool("sculta_simplify", dict(
            filename=sphere_name, target_triangles=100, max_volume_change=0))
        assert rejected.isError and set(folder.iterdir()) == before
        views = await invoke("render", filename=Path(reduced["path"]).name, view_size=192)
        png = base64.b64decode(views.content[1].data)
        assert views.content[1].mimeType == "image/png" and Path(views.content[0].text).read_bytes() == png
        image = Image.open(BytesIO(png))
        assert image.size == (384,384)
        for x in (96,288):
            for y in (96,288):
                assert image.getpixel((x,y)) != (15,34,46)
        distant = [dict(op="base",shape="box",dimensions=[1,1,1],translate=[1e9,0,0])]
        before = set(folder.iterdir())
        rejected = await client.call_tool("sculta_compose",dict(steps=distant,format="stl"))
        assert rejected.isError and "OBJ" in str(rejected.content)
        assert set(folder.iterdir()) == before
        assert (await compose(distant))["dimensions_xyz"] == [1,1,1]
        # Float32 can move a subdivision point outside the tetrahedron's
        # base without changing the total volume or edge incidence.
        subdivided = folder / "subdivided.obj"
        subdivided.write_text("v 0 10000000 0\nv 4 10000002.6 0\nv 0 10000004 0\n"
                              "v 0 10000000 4\nv 2 10000001.4 0\n"
                              "f 1 5 2\nf 2 5 3\nf 3 5 1\nf 1 2 4\nf 2 3 4\nf 3 1 4\n")
        mesh_step = dict(op="base", shape="model", filename=subdivided.name)
        model = (await invoke("3mf", filename=subdivided.name)).structuredContent
        for tool, params in (("compose", dict(steps=[mesh_step])),
                             ("3mf", dict(filename=Path(model["path"]).name))):
            before = set(folder.iterdir())
            rejected = await client.call_tool("sculta_"+tool, dict(params, format="stl"))
            assert rejected.isError and "STL precision" in str(rejected.content), rejected.content
            assert set(folder.iterdir()) == before
            saved = (await invoke(tool, **params, format="obj")).structuredContent
            report = await inspect(Path(saved["path"]).name)
            assert report["solid_check_passed"] and math.isclose(report["volume"], 32/3)
        near = await compose([dict(mesh_step, translate=[0, -1e7, 0])], "stl")
        assert math.isclose(near["volume"], 32/3)
        bad = folder / "nonfinite.obj"
        bad.write_text("v nan 0 0"+chr(10)+prefix+"f 1 2 3")
        assert (await client.call_tool("sculta_inspect",dict(filename=bad.name))).isError
        print("STL precision guard, OBJ fallback and invalid coordinates passed")
        print("Repair, volume-guarded simplification and MCP PNG feedback passed")
        # One MCP session with simultaneous inspection requests, including
        # a failed request, must not mix results or leave files behind.
        quad = folder/"negative.obj"
        quad.write_text("v 0 0 0\nv 2 0 0\nv 2 3 0\nv 0 3 0\nf -4/1 -3/2 -2/3 -1/4 # quad\n")
        signed = folder/"signed.stl"
        signed.write_bytes(bytes(80)+struct.pack("<I",2)+
            struct.pack("<12fH",0,0,1,0,0,0,2,0,0,2,3,0,0)+
            struct.pack("<12fH",0,0,1,-0.,0,0,2,3,-0.,0,3,0,0))
        invalid = folder/"truncated.stl"
        invalid.write_bytes(signed.read_bytes()[:-1])
        before = set(folder.iterdir())
        reports = await asyncio.gather(*(client.call_tool("sculta_inspect",dict(filename=f.name))
                                        for f in (quad,signed,invalid,source)*2))
        for i,reply in enumerate(reports):
            if i%4 == 2:
                assert reply.isError
            else:
                assert not reply.isError, reply.content
                info = reply.structuredContent
                if i%4 == 3:
                    assert info["solid_check_passed"]
                else:
                    assert (info["vertices"], info["triangles"], info["surface_area"]) == (4,2,6)
                    assert info["boundary_edges"] == 4 and info["winding_conflicts"] == 0
        assert before == set(folder.iterdir())
        print("Concurrent requests, signed zero, negative indices and truncated input passed")
        measured = await invoke("render", filename=Path(fixed["path"]).name,
                                expected_xyz=[1, 1, 1], view_size=128)
        assert measured.structuredContent["dimensions_match"]
        assert measured.structuredContent["solid_check_passed"]
        assert measured.content[1].mimeType == "image/png"
        assert measured.structuredContent == await inspect(Path(fixed["path"]).name, expected_xyz=[1,1,1])

        # At either coordinate limit the endpoints are exact, but their midpoint is not.
        side = 0.125
        previews = []
        for i, lo in enumerate((0., 1e15-side, -1e15)):
            hi = lo + side
            square = folder / f"square-{i}.obj"
            corners = [(lo,lo), (hi,lo), (hi,hi), (lo,hi)]
            square.write_text("".join(f"v {x:.3f} {y:.3f} {lo:.3f}\n" for x,y in corners) + "f 1 2 3 4\n")
            reply = await invoke("render", filename=square.name, view_size=128, inspect=True)
            assert reply.structuredContent["dimensions_xyz"] == [side, side, 0]
            assert reply.structuredContent["surface_area"] == side**2
            with Image.open(BytesIO(base64.b64decode(reply.content[1].data))) as view:
                assert view.getpixel((64, 192)) != (15, 34, 46)  # Center of the top view.
                previews.append(view.tobytes())
        assert previews[0] == previews[1] == previews[2]

        import numpy as np
        n = 500
        y, x = np.mgrid[:n+1, :n+1]
        coords = np.stack((x,y,np.sin(x/40)*10), axis=-1).reshape(-1,3)
        starts = np.arange(len(coords)).reshape(n+1,n+1)[:-1,:-1].reshape(-1,1)
        grid = np.vstack((starts+[0,1,n+1], starts+[1,n+2,n+1]))
        data = np.zeros(len(grid), dtype=[("n","<f4",3),("v","<f4",(3,3)),("a","<u2")])
        data["v"] = coords[grid]
        big = folder / "grid.stl"
        with big.open("wb") as stream:
            stream.write(bytes(80)+struct.pack("<I",len(grid)))
            data.tofile(stream)
        assert big.stat().st_size == 25000084
        preview = await invoke("render", filename=big.name, view_size=128, inspect=True)
        report = preview.structuredContent
        assert report["triangles"] == 500000 and report["boundary_edges"] == 2000
        assert report["volume"] is None and not report["solid_check_passed"]
        assert preview.content[1].mimeType == "image/png"
        with big.open("ab") as stream:
            stream.write(b"x")
        assert (await client.call_tool("sculta_render", dict(filename=big.name))).isError
        print("Combined measurements and 500k triangle STL preview passed")
        from xml.etree import ElementTree
        block = (await invoke("box", width=40, depth=24, height=12)).structuredContent
        block_name = Path(block["path"]).name
        for axis, plane, dims in [("x","yz",[24,12]), ("y","zx",[12,40]), ("z","xy",[40,24])]:
            cut = (await invoke("section", filename=block_name, axis=axis, offset=1)).structuredContent
            assert cut["dimensions_uv"] == dims and cut["plane_axes"] == plane
            assert cut["area"] == dims[0]*dims[1] and cut["perimeter"] == 2*sum(dims)
        tube = (await invoke("pipe", outer_radius=12, inner_radius=9, height=30,
                             segments=96, format="stl")).structuredContent
        tube_path = Path(tube["path"])
        raw_tube = tube_path.read_bytes()
        section = (await invoke("section", filename=tube_path.name)).structuredContent
        assert section["contours"] == 2
        assert math.isclose(section["area"], 48*math.sin(math.tau/96)*(12**2-9**2), rel_tol=1e-6)
        assert math.isclose(section["perimeter"], 192*math.sin(math.pi/96)*(12+9), rel_tol=1e-6)
        svg = ElementTree.parse(section["path"]).getroot()
        assert svg[0].get("fill-rule") == "evenodd" and svg[0].get("d").count("Z") == 2
        cad = (await invoke("section", filename=tube_path.name, format="dxf")).structuredContent
        pairs = Path(cad["path"]).read_text().splitlines()
        tags = list(zip(pairs[::2], pairs[1::2]))
        assert tags.count(("0","POLYLINE")) == tags.count(("0","SEQEND")) == 2
        assert tags.count(("70","1")) == 2 and tags[-1] == ("0","EOF")
        assert tube_path.read_bytes() == raw_tube

        # Translating a plate must not erase its through hole or move the
        # exported paths into the local frame used for measurement.
        ring = await compose([dict(op="base", shape="box", dimensions=[10,10,2]),
                              dict(op="difference", shape="box", dimensions=[2,2,4])])
        x, y, z = 1e12, -1e12, 5e11
        moved = await compose([dict(op="base", shape="model", filename=Path(ring["path"]).name,
                                    translate=[x,y,z])])
        name = Path(moved["path"]).name
        assert math.isclose(moved["volume"], 192, rel_tol=1e-12)
        assert math.isclose((await inspect(name))["volume"], 192)
        # A tool inside the existing opening must not count as a fresh cut.
        before = set(folder.iterdir())
        empty_cut = await client.call_tool("sculta_compose", dict(steps=[
            dict(op="base", shape="model", filename=name),
            dict(op="difference", shape="hole", dimensions=[0.5,4], translate=[x,y,z+1])]))
        assert empty_cut.isError and "no effect" in str(empty_cut.content)
        assert set(folder.iterdir()) == before

        # A narrow hole can change the volume by only a few ULPs.
        tiny = await compose([dict(op="base", shape="box", dimensions=[10,10,2]),
                              dict(op="difference", shape="hole", dimensions=[1e-7,2.1],
                                   translate=[0,0,1])])
        assert (await inspect(Path(tiny["path"]).name))["surface_area"] > 280

        # Machine the stock in place. The smaller cutters used to leave
        # coincident vertices when restoring the original coordinates.
        for radius, entry in [(1,1), (0.1,1.01)]:
            drilled = await compose([
                dict(op="base", shape="box", dimensions=[10,10,2], translate=[x,y,z]),
                dict(op="difference", shape="hole", dimensions=[radius,4], translate=[x-2,y,z+entry],
                     copies=2, pitch=[4,0,0], segments=64)])
            drilled_name = Path(drilled["path"]).name
            info = await inspect(drilled_name)
            assert info["solid_check_passed"] and info["degenerate_triangles"] == 0
            assert info["bounds_min"] == [x-5,y-5,z-1] and info["bounds_max"] == [x+5,y+5,z+1]
            assert math.isclose(drilled["volume"], info["volume"], rel_tol=1e-12)
            # At 1e12 the written coordinates are spaced about 0.00012 apart.
            net = 100 - 2*area*radius**2
            assert math.isclose(info["volume"], 2*net, abs_tol=0.001)
            holes = (await invoke("section", filename=drilled_name, offset=z)).structuredContent
            assert holes["contours"] == 3 and math.isclose(holes["area"], net, abs_tol=0.0005)

        cut = (await invoke("section", filename=name, offset=z)).structuredContent
        assert cut["contours"] == 2 and cut["dimensions_uv"] == [10,10]
        assert cut["area"] == 96 and cut["perimeter"] == 48
        svg = ElementTree.parse(cut["path"]).getroot()
        assert list(map(float, svg.get("viewBox").split())) == [x-5, -y-5, 10, 10]
        path_data = svg[0].get("d")
        assert path_data.count("Z") == 2 and f"{x-1} {y-1} " in path_data
        import ezdxf
        side = (await invoke("section", filename=name, axis="x",
                             offset=x, format="dxf")).structuredContent
        assert side["contours"] == 2 and side["dimensions_uv"] == [10,2]
        assert side["area"] == 16 and side["perimeter"] == 24
        paths = ezdxf.readfile(side["path"]).modelspace()
        vertices = {(p.x, p.y) for line in paths for p in line.points()}
        assert {(y+u, z+v) for u in (-5,-1,1,5) for v in (-1,1)} <= vertices
        # With one common slice tolerance, only the larger cube survived.
        distant = await compose([dict(op=op, shape="box", dimensions=[n]*3, translate=[u,0,0])
                                 for op, n, u in (("base", 8, -1e12), ("union", 2, 1e12))])
        pair_name = Path(distant["path"]).name
        both = (await invoke("section", filename=pair_name)).structuredContent
        assert both["contours"] == 2 and both["area"] == 68 and both["perimeter"] == 40
        assert both["dimensions_uv"] == [2e12+5, 8]
        small = (await invoke("section", filename=pair_name, axis="x", offset=1e12)).structuredContent
        assert small["contours"] == 1 and small["area"] == 4 and small["perimeter"] == 8
        before = set(folder.iterdir())
        for args in [dict(filename=pair_name, axis="x", offset=0),
                     dict(filename=name, offset=z+1), dict(filename=block_name, offset=6),
                     dict(filename=block_name, offset=-40),
                     dict(filename="../bad.stl"), dict(filename=block_name, axis="w")]:
            assert (await client.call_tool("sculta_section", args)).isError
        assert set(folder.iterdir()) == before
        print("XYZ sections, annular net area, inner perimeter, SVG and DXF passed")
        base_part = dict(name="base", filename=block_name)
        def mounted(name, **kwargs):
            return dict(name=name, filename=block_name, mate_to="base", **kwargs)
        prior = Path(block["path"]).read_bytes()
        arrangement = await invoke("assemble", parts=[
            base_part, mounted("cap", placement="+z"), mounted("left", placement="-x", offset=[-2,0,0]),
            mounted("bottom", placement="-z", offset=[0,0,1])])
        report = arrangement.structuredContent
        pairs = {(p["first"],p["second"]):p for p in report["pairs"]}
        assert len(pairs)==6 and report["interferences"] == 1
        assert pairs["base","cap"]["status"] == "contact"
        assert pairs["base","left"]["status"] == "separate"
        assert math.isclose(pairs["base","bottom"]["overlap_volume"], 40*24)
        assert report["instances"][1]["translation"] == [0,0,12]
        assert Path(report["assembly"]).read_text().count("o ") == 4
        with Path(report["bom"]).open(encoding="utf-8-sig", newline="") as stream:
            assert list(csv.reader(stream))[1:] == [[block_name, "4", "base cap left bottom"]]
        assert Path(report["exploded"]).read_bytes() == base64.b64decode(arrangement.content[1].data)
        assert Image.open(BytesIO(base64.b64decode(arrangement.content[1].data))).size == (640,640)
        assert Path(block["path"]).read_bytes() == prior
        # Moving the assembly must preserve a shallow overlap and a touching face.
        offset = [1e12, -1e12, 1e12]
        translated = (await invoke("assemble", parts=[
            dict(base_part, offset=offset), mounted("cap", placement="+z"),
            mounted("bottom", placement="-z", offset=[0,0,.125])])).structuredContent
        assert translated["instances"][0]["translation"] == offset
        assert translated["interferences"] == 1
        cap, bottom, gap = translated["pairs"]
        assert [p["status"] for p in (cap, bottom, gap)] == ["contact", "interference", "separate"]
        assert math.isclose(bottom["overlap_volume"], 40*24*.125)
        shaft = (await invoke("cylinder", radius=5, height=20)).structuredContent
        concentric = await invoke("assemble", parts=[
            dict(name="pipe", filename=tube_path.name),
            dict(name="shaft", filename=Path(shaft["path"]).name, mate_to="pipe")])
        assert concentric.structuredContent["pairs"][0]["status"] == "separate"
        near = await invoke("assemble", contact_tolerance=.01, parts=[
            base_part, mounted("top", placement="+z", rotate_deg=[90,0,0], offset=[0,0,.005])])
        assert near.structuredContent["pairs"][0]["status"] == "contact"
        before = set(folder.iterdir())
        for items in [[base_part,base_part], [mounted("bad"),base_part],
                      [base_part, dict(name="b",filename="../bad.obj")]]:
            assert (await client.call_tool("sculta_assemble",dict(parts=items))).isError
        assert set(folder.iterdir()) == before
        print("Assembly contact, clearance, interference, OBJ, BOM and exploded views passed")
        mechanical_cases = [
            ("gear", dict(teeth=24,module=2,width=8,bore=10)),
            ("fastener", dict(kind="bolt",diameter=8,length=30,outer=13)),
            ("fastener", dict(kind="nut",diameter=8,length=6,outer=13)),
            ("fastener", dict(kind="washer",diameter=8.4,length=1.6,outer=16,format="stl")),
            ("flange", dict(outer=80,bore=20,thickness=8,bolt_circle=60,hole_diameter=6,holes=6)),
            ("coupling", dict(outer=24,length=35,bore_a=10,bore_b=12)),
            ("spring", dict(mean_diameter=20,wire=2,pitch=5,turns=6)),
            ("bearing", dict(outer=32,bore=12,width=10,balls=8)),
        ]
        for tool, kwargs in mechanical_cases:
            print("Testing", tool, kwargs.get("kind",""), flush=True)
            result = (await invoke(tool, **kwargs)).structuredContent
            name = Path(result["path"]).name
            check = await inspect(name)
            assert check["solid_check_passed"] and check["volume"] > 0
            if tool == "gear":
                assert result["pitch_diameter"] == 48 and result["outside_diameter"] == 52
                assert math.isclose(check["dimensions_xyz"][0],52,abs_tol=1e-6)
            if tool == "flange":
                cut = (await invoke("section", filename=name, offset=0)).structuredContent
                assert cut["contours"] == 8 and len(result["hole_centers"]) == 6
            if tool == "spring":
                assert math.isclose(check["dimensions_xyz"][2],32)
        await check_bolt_precision(client, invoke, folder)
        await check_nut_precision(client, invoke, folder)
        await check_washer_precision(client, invoke, folder)
        await check_flange_precision(client, invoke, folder)
        await check_coupling_precision(client, invoke, folder)
        await check_bearing_precision(client, invoke, folder)
        # A radial/vertical section sweeps the same volume at any pitch.
        # Use the actual 16-sided section and 64 angular steps per turn.
        area = 16 * math.sin(math.tau/16) * .5**2 / 2
        volume_per_turn = area * 5 * 64 * math.sin(math.tau/64)
        for fmt, tolerance in [("obj", 1e-10), ("stl", 2e-6)]:
            for turns, pitch in ((1, 10), (1, 1000), (3, 1.125), (40, 5)):
                spring = (await invoke("spring", mean_diameter=10, wire=1, pitch=pitch,
                                       turns=turns, format=fmt)).structuredContent
                saved = await inspect(Path(spring["path"]).name)
                assert saved["solid_check_passed"] and saved["unused_vertices"] == 0
                assert saved["vertices"] == (64*turns+1)*16
                assert saved["triangles"] == 64*turns*16*2 + 2*14
                assert spring["axial_span"] == turns*pitch+1
                assert saved["dimensions_xyz"] == [11, 11, turns*pitch+1]
                expected = volume_per_turn * turns
                assert math.isclose(saved["volume"], expected, rel_tol=tolerance), saved
                assert math.isclose(spring["volume"], expected, rel_tol=tolerance)
        gearset = (await invoke("planetary",module=1,width=6,sun_bore=5,planet_bore=4)).structuredContent
        assert gearset["ring_teeth"] == 60 and gearset["nominal_ratio"] == 3.5
        assert len(gearset["models"]) == 3 and len(gearset["parts"]) == 5
        assembly = (await invoke("assemble",parts=gearset["parts"])).structuredContent
        assert assembly["interferences"] == 0, assembly["pairs"]

        # A 15.49 bore clears the nominal 15.5 root diameter but used to
        # split this gear into twelve closed pieces. Check the saved section
        # for a single outside contour and a through bore of the requested size.
        async def check_gear_bore(model, bore):
            name = Path(model["path"]).name
            assert (await inspect(name))["solid_check_passed"]
            cut = (await invoke("section", filename=name, format="dxf")).structuredContent
            assert cut["contours"] == 2, cut
            loops = ezdxf.readfile(cut["path"]).modelspace().query("POLYLINE")
            diameters = sorted(2*max(math.hypot(p.x, p.y) for p in loop.points()) for loop in loops)
            assert math.isclose(diameters[0], bore, rel_tol=1e-6)
            assert math.isclose(diameters[1], 20, rel_tol=1e-6)

        for fmt, bore in [("obj", 15.49), ("stl", 15.499)]:
            gear = (await invoke("gear", teeth=18, module=1, width=2, bore=bore, format=fmt)).structuredContent
            await check_gear_bore(gear, bore)
        thin = (await invoke("planetary", module=1, width=2, planet_bore=15.49)).structuredContent
        await check_gear_bore(thin["models"]["planet"], 15.49)

        before = set(folder.iterdir())
        for tool, kwargs in [
            ("planetary",dict(module=1,width=4,planets=5)),
            ("planetary",dict(module=1,width=2,planet_bore=15.49999)),
            ("planetary_motion",dict(module=1,width=4,rpm=0)),
            ("gear",dict(teeth=24,module=1,width=2,bore=22)),
            ("gear",dict(teeth=18,module=1,width=2,bore=15.49999)),
            ("spring",dict(mean_diameter=8,wire=2,pitch=1,turns=2)),
            ("flange",dict(outer=30,bore=10,thickness=4,bolt_circle=28,hole_diameter=5,holes=6)),
        ]:
            assert (await client.call_tool("sculta_"+tool,kwargs)).isError
        assert set(folder.iterdir()) == before
        from imageio_ffmpeg import read_frames
        motion = (await invoke("planetary_motion", module=1, width=6, rpm=21,
                               seconds=1, fps=12)).structuredContent
        assert motion["ratio"] == 3.5 and motion["carrier_rpm"] == 6
        assert motion["planet_rpm"] == -14
        video = read_frames(motion["path"])
        assert next(video)["size"] == (960, 540)
        frames = list(video)
        assert len(frames) == motion["frames"] == 12 and frames[0] != frames[-1]
        offset = (await invoke("planetary_motion", module=1, width=6, rpm=-21,
                               seconds=1, fps=12, phase_error_deg=10)).structuredContent
        assert offset["carrier_rpm"] == -6 and offset["planet_rpm"] == 14
        assert offset["peak_pair_volume"] > motion["peak_pair_volume"]
        assert offset["interference_frames"] == list(range(12))
        before = set(folder.iterdir())
        scan = (await invoke("planetary_motion", module=2, width=6, rpm=-21, seconds=1,
                             fps=12, phase_error_deg=10, export_csv=True, video=False)).structuredContent
        report = Path(scan["csv_path"])
        assert scan["path"] is None and set(folder.iterdir()) - before == {report}
        assert scan["peak_pair_volume"] == offset["peak_pair_volume"]*4
        with report.open(newline="") as source:
            rows = list(csv.DictReader(source))
        assert len(rows) == 12*3*2
        assert {(r["planet"], r["mate"]) for r in rows} == {
            (f"planet_{i}", mate) for i in range(1,4) for mate in ("ring","sun")}
        top = max(rows, key=lambda r: float(r["overlap_volume"]))
        assert scan["worst_interference"] == dict(frame=int(top["frame"]),
            seconds=int(top["frame"])/12, planet=top["planet"], mate=top["mate"],
            overlap_volume=float(top["overlap_volume"]))
        assert {int(r["frame"]) for r in rows if r["interference"] == "1"} == set(scan["interference_frames"])
        assert motion["csv_path"] is None
        await check_planetary_phases(invoke)
        piston = (await invoke("slider_crank", crank_radius=10, rod_length=40,
                               rpm=60, seconds=1, fps=12)).structuredContent
        assert piston["stroke"] == 20 and piston["period_seconds"] == 1
        clip = read_frames(piston["path"])
        assert next(clip)["size"] == (960, 540)
        assert sum(1 for _ in clip) == 12
        with Path(piston["csv_path"]).open(newline="") as source:
            samples = [{k:float(v) for k,v in row.items()} for row in csv.DictReader(source)]
        assert len(samples) == 12
        assert samples[0]["displacement"] == 20 and samples[6]["displacement"] == 0
        assert math.isclose(samples[3]["velocity"], -10*math.tau)
        assert math.isclose(samples[0]["acceleration"], -12.5*math.tau**2)
        for s in samples:
            assert math.isclose(math.hypot(s["slider_x"]-s["pin_x"], s["pin_y"]), 40)

        async def slider_cycle(radius, rod, start, rpm):
            result = (await invoke("slider_crank", crank_radius=radius, rod_length=rod,
                                   start_deg=start, rpm=rpm, seconds=1, fps=12, video=False)).structuredContent
            with Path(result["csv_path"]).open(newline="") as stream:
                return [{k:float(v) for k,v in row.items()} for row in csv.DictReader(stream)]

        # At 120 degrees, expand in the one-ulp length difference d. Terms
        # beyond first order are negligible compared with the relative tolerance.
        rod = math.nextafter(1., math.inf)
        d = rod - 1
        close = await slider_cycle(1, rod, 0, 60)
        s = close[4]
        assert math.isclose(s["slider_x"], 2*d, rel_tol=1e-12)
        assert math.isclose(s["displacement"], d, rel_tol=1e-12)
        assert math.isclose(s["velocity"], -2*math.sqrt(3)*math.tau*d, rel_tol=1e-12)
        assert math.isclose(s["acceleration"], 14*math.tau**2*d, rel_tol=1e-12)
        assert close[3]["pin_x"] == close[9]["pin_x"] == 0
        assert close[6]["slider_x"] == d and close[6]["velocity"] == 0

        # Just past vertical, pin_y rounds to 1 but pin_x still affects the rod.
        offset = 2**-21
        a = math.radians(offset)
        q = math.sqrt(a*a + 2*d)
        s = (await slider_cycle(1, rod, 90+offset, -60))[0]
        assert math.isclose(s["slider_x"], q-a, rel_tol=1e-12)
        assert math.isclose(s["displacement"], q-a-d, rel_tol=1e-12)
        assert math.isclose(s["velocity"], math.tau*(1-a/q), rel_tol=1e-12)
        assert math.isclose(s["acceleration"], math.tau**2*2*d/q**3, rel_tol=1e-12)
        # Travel near the left limit can be much smaller than one ulp of slider_x.
        r = .0002
        s = (await slider_cycle(r, 1e5, 180+offset, 60))[0]
        assert math.isclose(s["displacement"], r*a*a/2*(1-r/1e5), rel_tol=1e-12)
        limits = await slider_cycle(1, 1.2, 1e-7, 60)
        assert all(0 <= row["displacement"] <= 2 for row in limits)
        assert all(1.2-1 <= row["slider_x"] <= 1.2+1 for row in limits)
        before = set(folder.iterdir())
        reverse = (await invoke("slider_crank", crank_radius=10, rod_length=40,
                                rpm=-60, seconds=1, fps=12, video=False,
                                export_csv=False)).structuredContent
        assert math.isclose(reverse["sampled_peak_speed"], piston["sampled_peak_speed"])
        for length in (9, 10):
            assert (await client.call_tool("sculta_slider_crank",
                          dict(crank_radius=10, rod_length=length))).isError
        assert set(folder.iterdir()) == before
        stages = [dict(driver=20, driven=40), dict(driver=24, driven=48)]
        geared = (await invoke("slider_crank", crank_radius=10, rod_length=40,
                               rpm=120, fps=12, seconds=1, gear_stages=stages)).structuredContent
        assert geared["shaft_rpm"] == [120, -60, 30]
        assert geared["period_seconds"] == 2 and geared["reduction_ratio"] == 4
        with Path(geared["csv_path"]).open(newline="") as source:
            mid = list(csv.DictReader(source))[6]
        assert [float(mid[f"shaft_{i}_delta_deg"]) for i in range(3)] == [360, -180, 90]
        assert float(mid["crank_deg"]) == 90
        assert math.isclose(float(mid["velocity"]), -10*math.pi)
        assert piston["shaft_rpm"] == [60] and "shaft_0_delta_deg" not in samples[0]
        single = (await invoke("slider_crank", crank_radius=10, rod_length=40,
                               rpm=60, gear_stages=stages[:1], video=False,
                               export_csv=False)).structuredContent
        assert single["crank_rpm"] == -30
        before = set(folder.iterdir())
        # The limit applies to the final shaft, in either direction.
        for tool, dimensions, gears, shafts in [
            ("slider_crank", dict(crank_radius=10, rod_length=40), [(40, 28)], [84, -120]),
            ("four_bar", dict(ground=80, crank=20, coupler=75, output=55), [(25, 18)], [-86.4, 120]),
            ("cam", dict(base_radius=20, lift=10), [(40, 20), (20, 28)], [84, -168, 120]),
        ]:
            pairs = [dict(driver=a, driven=b) for a, b in gears]
            result = (await invoke(tool, **dimensions, rpm=shafts[0], gear_stages=pairs,
                                   video=False, export_csv=False)).structuredContent
            assert result["shaft_rpm"] == shafts and result["period_seconds"] == 0.5
            assert result["cam_rpm" if tool == "cam" else "crank_rpm"] == shafts[-1]
        # Both exceed the limit, even though the second speed rounds to -120.0.
        for rpm, driver, driven in [(math.nextafter(62, math.inf), 60, 31),
                                    (103.63636363636364, 22, 19)]:
            rejected = await client.call_tool("sculta_slider_crank", dict(
                crank_radius=10, rod_length=40, rpm=rpm, video=False,
                gear_stages=[dict(driver=driver, driven=driven)]))
            assert rejected.isError and "120 rpm" in str(rejected.content), rejected.content
        for invalid in (stages*3, [dict(driver=40, driven=20)], [dict(driver=0, driven=20)]):
            assert (await client.call_tool("sculta_slider_crank", dict(
                crank_radius=10, rod_length=40, rpm=120, gear_stages=invalid))).isError
        assert set(folder.iterdir()) == before
        linkage = dict(ground=80, crank=20, coupler=75, output=55, rpm=60,
                       fps=12, seconds=1, trace_fraction=.25)
        for branch, sign in [("left", 1), ("right", -1)]:
            result = (await invoke("four_bar", **linkage, branch=branch,
                                   video=sign == 1)).structuredContent
            if sign == 1:
                clip = read_frames(result["path"])
                assert next(clip)["size"] == (960, 540)
                assert sum(1 for _ in clip) == 12
            else:
                assert result["path"] is None
            with Path(result["csv_path"]).open(newline="") as source:
                poses = [{k:float(v) for k,v in r.items()} for r in csv.DictReader(source)]
            assert len(poses) == 12 and poses[0]["joint_y"]*sign > 0
            for p in poses:
                x, y = p["pin_x"], p["pin_y"]
                u, v = p["joint_x"], p["joint_y"]
                assert math.isclose(math.hypot(x-u, y-v), 75)
                assert math.isclose(math.hypot(u-80, v), 55)
                assert math.isclose(p["trace_x"], .75*x+.25*u, abs_tol=1e-10)
                assert math.isclose(p["trace_y"], .75*y+.25*v, abs_tol=1e-10)
                cosine = ((u-x)*(u-80)+(v-y)*v)/(75*55)
                assert math.isclose(p["transmission_deg"], math.degrees(math.acos(abs(cosine))))
            assert min(p["transmission_deg"] for p in poses) == result["sampled_min_transmission_deg"]
        await check_four_bar_precision(invoke)
        before = set(folder.iterdir())
        driven = (await invoke("four_bar", **linkage, video=False, export_csv=False,
                               gear_stages=[dict(driver=20, driven=40)])).structuredContent
        assert driven["crank_rpm"] == -30 and driven["period_seconds"] == 2
        for bad in [dict(output=25), dict(output=15), dict(crank=80), dict(trace_fraction=2)]:
            assert (await client.call_tool("sculta_four_bar", linkage | bad)).isError
        assert set(folder.iterdir()) == before
        cam_args = dict(base_radius=20, lift=10, rpm=60, seconds=1, fps=12)
        cam = (await invoke("cam", **cam_args, mesh="stl")).structuredContent
        assert cam["low_dwell_deg"] == 60 and cam["period_seconds"] == 1
        clip = read_frames(cam["path"])
        assert next(clip)["size"] == (960, 540) and sum(1 for _ in clip) == 12
        with Path(cam["csv_path"]).open(newline="") as source:
            cycle = [{k:float(v) for k,v in row.items()} for row in csv.DictReader(source)]
        assert len(cycle) == 12
        for i, travel in [(0,0), (2,5), (4,10), (5,10), (6,10), (8,5), (10,0), (11,0)]:
            assert math.isclose(cycle[i]["displacement"], travel, abs_tol=1e-10)
        assert math.isclose(cycle[2]["velocity"], 60)
        assert math.isclose(cycle[8]["velocity"], -60)
        assert cycle[2]["acceleration"] == cycle[8]["acceleration"] == 0
        for i, sign in [(1, 1), (3, -1), (7, -1), (9, 1)]:
            assert math.isclose(cycle[i]["acceleration"], sign*90*math.tau)
        assert cycle[5]["velocity"] == cycle[5]["acceleration"] == 0
        assert cam["sampled_peak_pressure_deg"] == max(p["pressure_deg"] for p in cycle)
        back = (await invoke("cam", **cam_args, mesh="obj", video=False, start_deg=60,
                             gear_stages=[dict(driver=20, driven=40)])).structuredContent
        assert back["cam_rpm"] == -30 and back["path"] is None
        with Path(back["csv_path"]).open(newline="") as source:
            assert math.isclose(float(next(csv.DictReader(source))["velocity"]), -30)
        for item in (cam, back):
            assert (await inspect(Path(item["model"]["path"]).name))["solid_check_passed"]
        await check_cam_precision(invoke)
        before = set(folder.iterdir())
        assert (await client.call_tool("sculta_cam", cam_args | {"rise_deg":200})).isError
        assert set(folder.iterdir()) == before
        from zipfile import ZipFile
        # Two tetrahedra touch at the origin but use distinct indices there.
        # Vertex 5 in prefix is unused, so only the second shell needs remapping.
        sparse = folder / "sparse.obj"
        sparse.write_text(prefix + "v 0 0 0\nv -1 0 0\nv 0 -1 0\nv 0 0 -1\n"
                                   "f 1 3 2\nf 1 2 4\nf 1 4 3\nf 2 3 4\n"
                                   "f 6 7 8\nf 6 9 7\nf 6 8 9\nf 7 9 8\n")
        # Welding the shared point must not turn two shells into one for repair.
        before = set(folder.iterdir())
        for fill in (False, True):
            rejected = await client.call_tool("sculta_repair", dict(
                filename=sparse.name, fill_small_holes=fill))
            assert rejected.isError and "one connected shell" in str(rejected.content), rejected.content
            assert set(folder.iterdir()) == before
        compact = (await invoke("3mf", filename=sparse.name)).structuredContent
        with ZipFile(compact["path"]) as archive:
            model = ElementTree.fromstring(archive.read("3D/3dmodel.model"))
        vertices = model.findall(".//{*}vertex")
        triangles = model.findall(".//{*}triangle")
        assert [tuple(float(v.attrib[k]) for k in "xyz") for v in vertices] == [
            (0,0,0), (1,0,0), (0,1,0), (0,0,1), (0,0,0), (-1,0,0), (0,-1,0), (0,0,-1)]
        assert [tuple(int(t.attrib[k]) for k in ("v1","v2","v3")) for t in triangles] == [
            (0,2,1), (0,1,3), (0,3,2), (1,2,3), (4,5,6), (4,7,5), (4,6,7), (5,7,6)]
        packed = (await invoke("3mf", filename=block_name)).structuredContent
        package = Path(packed["path"])
        assert packed["triangles"] == 12 and package.suffix == ".3mf"
        with ZipFile(package) as archive:
            assert archive.testzip() is None
            entries = {k:archive.read(k) for k in archive.namelist()}
        for fmt in ("obj", "stl"):
            out = (await invoke("3mf", filename=package.name, format=fmt)).structuredContent
            report = await inspect(Path(out["path"]).name, expected_xyz=[40,24,12])
            assert report["solid_check_passed"] and report["dimensions_match"]
            assert math.isclose(report["volume"], 11520)
            if fmt == "stl":
                again = (await invoke("3mf", filename=Path(out["path"]).name)).structuredContent
                assert again["triangles"] == 12
        # Follow the relationship, even with mixed case and a different default model.
        rels, mesh = "_rels/.rels", "3D/3dmodel.model"
        cm_mesh = entries[mesh].replace(b"millimeter", b"centimeter")
        with ZipFile(folder/"mixed.3mf", "w") as archive:
            archive.writestr("[Content_Types].xml", entries["[Content_Types].xml"])
            archive.writestr("_RELS/.Rels", entries[rels].replace(b"/3D/3dmodel.model", b"3D/Parts/K.model"))
            archive.writestr(mesh, cm_mesh)
            archive.writestr("3D/Parts/\u212a.model", cm_mesh)  # Kelvin sign is not ASCII K.
            archive.writestr("3d/parts/k.MODEL", entries[mesh])
        for fmt in ("obj", "stl"):
            mixed = (await invoke("3mf", filename="mixed.3mf", format=fmt)).structuredContent
            report = await inspect(Path(mixed["path"]).name, expected_xyz=[40,24,12])
            assert report["dimensions_match"] and math.isclose(report["volume"], 11520)
        # Duplicate entries must fail even when one spelling matches exactly.
        for key, data in ((mesh, cm_mesh), (rels, entries[rels])):
            for alias in (key, key.swapcase()):
                with ZipFile(folder/"duplicate.3mf", "w") as archive:
                    for part, payload in entries.items():
                        archive.writestr(part, payload)
                    with warnings.catch_warnings():
                        warnings.filterwarnings("ignore", "Duplicate name:", UserWarning)
                        archive.writestr(alias, data)
                before = set(folder.iterdir())
                rejected = await client.call_tool("sculta_3mf", dict(filename="duplicate.3mf", format="obj"))
                assert rejected.isError and "Ambiguous 3MF part" in str(rejected.content), rejected.content
                assert set(folder.iterdir()) == before
        def modified(name, old, new):
            with ZipFile(folder/name, "w") as archive:
                for key, data in entries.items():
                    archive.writestr(key, data.replace(old,new))
        modified("missing.3mf", b"/3D/3dmodel.model", b"/3D/other.model")
        before = set(folder.iterdir())
        missing = await client.call_tool("sculta_3mf", dict(filename="missing.3mf", format="obj"))
        assert missing.isError and "Missing 3MF part" in str(missing.content), missing.content
        assert set(folder.iterdir()) == before
        # Unreferenced positions cannot affect coordinate limits or STL precision.
        modified("unused.3mf", b'</vertices>',
                 b'<vertex x="1e16" y="2" z="3"/><vertex x="1e16" y="2" z="3"/></vertices>')
        for fmt in ("obj", "stl"):
            cleaned = (await invoke("3mf", filename="unused.3mf", format=fmt)).structuredContent
            report = await inspect(Path(cleaned["path"]).name, expected_xyz=[40,24,12])
            assert report["solid_check_passed"] and report["dimensions_match"]
            assert report["vertices"] == 8 and math.isclose(report["volume"], 11520)
        modified("cm.3mf", b'millimeter', b'centimeter')
        cm = (await invoke("3mf", filename="cm.3mf", format="obj")).structuredContent
        assert (await inspect(Path(cm["path"]).name, expected_xyz=[400,240,120]))["dimensions_match"]
        # A reflected build item needs reversed winding to retain positive volume.
        modified("mirror.3mf", b'<item objectid="1"',
                 b'<item objectid="1" transform="-2 0 0 0 1 0 0 0 1 7 3 -5"')
        original = await inspect(block_name)
        for fmt in ("obj", "stl"):
            mirrored = (await invoke("3mf", filename="mirror.3mf", format=fmt)).structuredContent
            check = await inspect(Path(mirrored["path"]).name, expected_xyz=[80,24,12])
            assert check["solid_check_passed"] and check["dimensions_match"]
            assert math.isclose(check["volume"], 23040)
            _, y, z = original["bounds_min"]
            assert check["bounds_min"] == [7-2*original["bounds_max"][0], y+3, z-5]
        # Scaling these two X planes before cancelling their large offset
        # rounds their separation to 0.25. Both exports must retain 0.1875.
        far_model = ElementTree.fromstring(entries[mesh])
        for v in far_model.findall(".//{*}vertex"):
            v.set("x", "1000000000000000.125" if float(v.get("x")) > 0 else "1000000000000000")
            v.set("y", "1" if float(v.get("y")) > 0 else "-1")
            v.set("z", "2" if float(v.get("z")) > 0 else "-2")
        far_model.find(".//{*}item").set(
            "transform", "-1.5 0 0 0 1 0 0 0 1 1500000000000000 0 0")
        far_file = folder/"far-placed.3mf"
        with ZipFile(far_file, "w") as archive:
            for key, data in entries.items():
                archive.writestr(key, ElementTree.tostring(far_model) if key == mesh else data)
        before = far_file.read_bytes()
        for fmt in ("obj", "stl"):
            out = (await invoke("3mf", filename=far_file.name, format=fmt)).structuredContent
            check = await inspect(Path(out["path"]).name, expected_xyz=[.1875, 2, 4], tolerance=0)
            assert check["solid_check_passed"] and check["dimensions_match"], check
            assert check["bounds_min"] == [-.1875, -1, -2] and check["bounds_max"] == [0, 1, 2]
            assert check["volume"] == 1.5
        assert far_file.read_bytes() == before
        # The XML positions describe adjacent float64 millimeter planes.
        # Rounding in source units first used to double the width or erase it.
        for unit, lo, hi, start, one_mm in [
            ("centimeter", "80000000000000.0375", "80000000000000.05", 8e14+.375, .1),
            ("micron", "800000000000002625", "800000000000002750", 8e14+2.625, 1000),
        ]:
            model = ElementTree.fromstring(entries[mesh])
            model.set("unit", unit)
            for v in model.findall(".//{*}vertex"):
                v.set("x", hi if float(v.get("x")) > 0 else lo)
                for axis in "yz":
                    v.set(axis, str(one_mm if float(v.get(axis)) > 0 else -one_mm))
            name = unit + "-offset.3mf"
            modified(name, entries[mesh], ElementTree.tostring(model))
            result = (await invoke("3mf", filename=name, format="obj")).structuredContent
            saved = await inspect(Path(result["path"]).name)
            assert result["source_unit"] == unit and result["unit"] == "millimeter"
            assert saved["solid_check_passed"] and saved["bounds_min"] == [start, -1, -1]
            assert saved["dimensions_xyz"] == [.125, 2, 2] and saved["volume"] == .5
            before = set(folder.iterdir())
            rejected = await client.call_tool("sculta_3mf", dict(filename=name, format="stl"))
            assert rejected.isError and "STL precision" in str(rejected.content)
            assert set(folder.iterdir()) == before
        modified("singular.3mf", b'<item objectid="1"',
                 b'<item objectid="1" transform="0 0 0 0 1 0 0 0 1 0 0 0"')
        modified("oversized.3mf", b'<item objectid="1"',
                 b'<item objectid="1" transform="1e14 0 0 0 1e14 0 0 0 1e14 0 0 0"')
        # One X plane lands exactly on the limit, the other one ULP beyond it.
        over = ElementTree.fromstring(cm_mesh)
        for v in over.findall(".//{*}vertex"):
            v.set("x", "100000000000000.0125" if float(v.get("x")) > 0 else "100000000000000")
        modified("oversized-unit.3mf", entries[mesh], ElementTree.tostring(over))
        modified("invalid.3mf", b'<triangle v1="', b'<triangle v1="99999')
        # Each malformed document still contains the complete original solid.
        # Reject ambiguous structure before the importer can silently flatten it.
        modified("components.3mf", b'</mesh>', b'</mesh><components/>')
        modified("meshes.3mf", b'</mesh>', b'</mesh><mesh/>')
        modified("vertices.3mf", b'</vertices>', b'</vertices><vertices/>')
        modified("triangles.3mf", b'</triangles>', b'</triangles><triangles/>')
        before = set(folder.iterdir())
        for fmt in ("obj", "stl"):
            assert (await client.call_tool("sculta_3mf", dict(filename="oversized.3mf", format=fmt))).isError
            rejected = await client.call_tool("sculta_3mf", dict(filename="oversized-unit.3mf", format=fmt))
            assert rejected.isError and "excessive 3MF coordinates" in str(rejected.content)
        for name in ("invalid.3mf", "singular.3mf", "../cm.3mf", "components.3mf",
                     "meshes.3mf", "vertices.3mf", "triangles.3mf"):
            assert (await client.call_tool("sculta_3mf", dict(filename=name, format="obj"))).isError
        assert set(folder.iterdir()) == before
        plate_args = dict(width=100, depth=80, thickness=20)
        pattern = [dict(x=10,y=10,diameter=8), dict(x=50,y=40,diameter=35)]
        drawing = (await invoke("plate_drawing", **plate_args, holes=pattern)).structuredContent
        pdf, dxf, table = (Path(drawing["paths"][k]) for k in ("pdf","dxf","csv"))
        assert pdf.read_bytes().startswith(b"%PDF-")
        doc = ezdxf.readfile(dxf)
        assert doc.units == ezdxf.units.MM and not doc.audit().errors
        border, *circles = doc.modelspace()
        assert border.closed and list(border.get_points("xy")) == [(0,0),(100,0),(100,80),(0,80)]
        with table.open(newline="") as source:
            records = list(csv.DictReader(source))
        assert len(records) == len(circles) == 2
        for row, circle, h in zip(records, circles, pattern):
            assert circle.dxf.center == (h["x"], h["y"], 0)
            assert circle.dxf.radius*2 == float(row["diameter_mm"]) == h["diameter"]
            assert float(row["x_mm"]) == h["x"] and float(row["y_mm"]) == h["y"]
            assert float(row["depth_mm"]) == 20
        before = set(folder.iterdir())
        for bad in [dict(x=4,y=70,diameter=8),dict(x=18,y=10,diameter=8),
                    dict(x=10,y=10,diameter=3),dict(x=70.0001,y=20,diameter=2)]:
            assert (await client.call_tool("sculta_plate_drawing", plate_args | dict(holes=pattern+[bad]))).isError
        assert set(folder.iterdir()) == before
        assert len(records[0]) == 6
        mixed = {"width":160,"depth":100,"thickness":20,"holes":[{"x":15,"y":15,"diameter":8,"thread_pitch":1.25},{"x":145,"y":15,"diameter":8,"depth":12},{"x":15,"y":85,"diameter":8,"recess":"counterbore","outer":16,"recess_depth":5},{"x":145,"y":85,"diameter":8,"recess":"countersink","outer":16,"recess_depth":4},{"x":80,"y":65,"diameter":36,"depth":8}],"pockets":[{"x":80,"y":24,"width":76,"height":16,"depth":6}],"linear_tolerance":0.1}
        review = (await invoke("plate_drawing", **mixed)).structuredContent
        assert review["net_volume_mm3"] is None and review["pocket_count"] == 1
        drawing_doc = ezdxf.readfile(review["paths"]["dxf"])
        assert not drawing_doc.audit().errors
        assert [e.dxf.layer for e in drawing_doc.modelspace()] == [
            "OUTLINE","THREAD_NOMINAL","BLIND_Z12","HOLES","CBORE_Z5",
            "HOLES","CSINK_Z4","BLIND_Z8","POCKET_Z6"]
        with open(review["paths"]["csv"], newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert rows[0]["pitch_mm"] == "1.25" and float(rows[3]["recess_depth_mm"]) == 4
        assert float(rows[-1]["width_mm"]) == 76 and float(rows[-1]["linear_tolerance_mm"]) == .1
        assert set(review["paths"]) == {"pdf","dxf","csv"}
        before = set(folder.iterdir())
        assert (await client.call_tool("sculta_plate_drawing", mixed | dict(include_models=True))).isError
        assert set(folder.iterdir()) == before
        preview = (await invoke("plate_drawing", **mixed, include_models=True,
                                nominal_thread_preview=True)).structuredContent
        assert preview["nominal_thread_preview"] and preview["net_volume_mm3"] is None
        assert "nominal-preview" in Path(preview["paths"]["3mf"]).name
        del mixed["holes"][0]
        plain = (await invoke("plate_drawing", **mixed, include_models=True)).structuredContent
        assert set(plain["paths"]) == {"pdf","dxf","csv","stl","3mf"}
        exported = (await invoke("3mf", filename=Path(plain["paths"]["3mf"]).name,
                                 format="obj")).structuredContent
        for model in (plain["paths"]["stl"],exported["path"]):
            report = await inspect(Path(model).name, expected_xyz=[160,100,20])
            assert report["solid_check_passed"] and report["dimensions_match"]
            assert math.isclose(report["volume"],plain["mesh_volume_mm3"],rel_tol=1e-7)
        assert math.isclose(plain["mesh_volume_mm3"],plain["net_volume_mm3"],rel_tol=0.0001)
        # Below every blind floor only the two through bores remain.
        bottom = (await invoke("section",filename=Path(plain["paths"]["stl"]).name,
                               axis="z",offset=2)).structuredContent
        assert math.isclose(bottom["area"],160*100-128*16*math.sin(math.tau/128),abs_tol=.01)
        removed = math.pi*(16*12+16*40+48*5+4*(64+32-32)/3+324*8)+76*16*6
        assert math.isclose(plain["net_volume_mm3"], 160*100*20-removed)
        # A whole-plate relative tolerance can hide both 0.001 mm deep cuts.
        shallow = (await invoke("plate_drawing", width=10000, depth=10, thickness=3,
                                holes=[dict(x=10,y=5,diameter=1,depth=.001)],
                                pockets=[dict(x=5,y=5,width=1,height=2,depth=.001)],
                                include_models=True)).structuredContent
        cut_area = 2 + 128*.5**2*math.sin(math.tau/128)/2
        assert math.isclose(300000-shallow["mesh_volume_mm3"], cut_area*.001, abs_tol=1e-6)
        reopened = (await invoke("3mf", filename=Path(shallow["paths"]["3mf"]).name,
                                 format="obj")).structuredContent
        for model in (shallow["paths"]["stl"], reopened["path"]):
            name = Path(model).name
            below = (await invoke("section", filename=name, offset=2.999-1e-6)).structuredContent
            above = (await invoke("section", filename=name, offset=2.999+1e-6)).structuredContent
            assert (below["contours"], above["contours"]) == (1, 3)
            assert math.isclose(below["area"]-above["area"], cut_area, abs_tol=1e-6)
        # Distinct float32 endpoints can still turn a 0.001 mm cut into
        # 0.001953125 mm. Reject the mesh without losing drawing-only export.
        narrow = dict(x=9999, y=5, width=.001, height=2, depth=1)
        long_plate = dict(width=10000, depth=10, thickness=3, holes=[])
        drawing_only = (await invoke("plate_drawing", **long_plate, pockets=[narrow])).structuredContent
        assert set(drawing_only["paths"]) == {"pdf", "dxf", "csv"}
        with open(drawing_only["paths"]["csv"], newline="") as stream:
            assert float(next(csv.DictReader(stream))["width_mm"]) == .001
        near = (await invoke("plate_drawing", **long_plate, pockets=[dict(narrow, x=1)],
                             include_models=True)).structuredContent
        assert math.isclose(300000-near["mesh_volume_mm3"], .002, abs_tol=1e-6)
        # The full span still rounds correctly, but only one end loses the
        # specified radius. Check the high X end, low Y end and a slot tip.
        corner = dict(x=9000.001, y=5, width=6.010, height=5, radius=1.109, depth=1)
        rotated = dict(x=5, y=9000.001, width=5, height=6.021, radius=1.135, depth=1)
        tall_plate = dict(long_plate, width=10, depth=10000)
        drawing_only = (await invoke("plate_drawing", **long_plate, pockets=[corner])).structuredContent
        assert set(drawing_only["paths"]) == {"pdf", "dxf", "csv"}
        with open(drawing_only["paths"]["csv"], newline="") as stream:
            assert float(next(csv.DictReader(stream))["radius_mm"]) == 1.109
        # Moving just 0.001 mm preserves both radii at the same nominal size.
        aligned = (await invoke("plate_drawing", **tall_plate, pockets=[dict(rotated, y=9000)],
                                include_models=True)).structuredContent
        assert set(aligned["paths"]) == {"pdf", "dxf", "csv", "stl", "3mf"}
        before = set(folder.iterdir())
        for axis, plate, pocket in [("X", long_plate, corner), ("Y", tall_plate, rotated),
                                    ("X", long_plate, dict(corner, x=9000.005, width=2.218))]:
            args = dict(plate, pockets=[pocket], include_models=True)
            rejected = await client.call_tool("sculta_plate_drawing", args)
            assert rejected.isError and f"corner radius along {axis}" in str(rejected.content)
            assert "include_models=false" in str(rejected.content)
            assert set(folder.iterdir()) == before
        for args in [
            dict(long_plate, pockets=[narrow]),
            dict(tall_plate, pockets=[dict(x=5, y=9999, width=2, height=.001, depth=1)]),
            dict(width=10, depth=10, thickness=9999.98, holes=[dict(x=5, y=5, diameter=1, depth=.001)]),
            dict(long_plate, holes=[dict(x=9998, y=5, diameter=1.001, recess="counterbore",
                                         outer=2, recess_depth=1)]),
            dict(long_plate, holes=[dict(x=9998, y=5, diameter=1, recess="countersink",
                                         outer=2.001, recess_depth=1)]),
            dict(width=10, depth=10, thickness=9999.98,
                 holes=[dict(x=5, y=5, diameter=1, recess="counterbore", outer=2, recess_depth=.001)]),
        ]:
            rejected = await client.call_tool("sculta_plate_drawing", dict(args, include_models=True))
            assert rejected.isError and "include_models=false" in str(rejected.content), rejected.content
            assert set(folder.iterdir()) == before
        # The diameter still rounds correctly but some ring vertices coincide.
        tiny_bore = dict(width=10000, depth=10, thickness=3,
                         holes=[dict(x=9995,y=5,diameter=.002)], include_models=True)
        rejected = await client.call_tool("sculta_plate_drawing", tiny_bore)
        assert rejected.isError and "vertices merge" in str(rejected.content)
        assert set(folder.iterdir()) == before
        # A wider blind bore can keep every vertex and its nominal span
        # while triangles on its floor flip in the shared STL/3MF mesh.
        blind = dict(x=9998, y=5, diameter=.07, depth=1)
        args = dict(long_plate, holes=[blind], include_models=True)
        rejected = await client.call_tool("sculta_plate_drawing", args)
        assert rejected.isError and "orientation" in str(rejected.content), rejected.content
        assert "include_models=false" in str(rejected.content) and set(folder.iterdir()) == before
        near = (await invoke("plate_drawing", **dict(args, holes=[dict(blind, x=1)]))).structuredContent
        assert {"stl", "3mf"} <= set(near["paths"])
        before = set(folder.iterdir())
        for bad in [dict(x=80,y=24,diameter=2), dict(x=38,y=24,diameter=8),
                    dict(x=20,y=20,diameter=8,depth=20),
                    dict(x=20,y=20,diameter=8,recess="counterbore",outer=6,recess_depth=3)]:
            args = mixed | dict(holes=mixed["holes"]+[bad])
            assert (await client.call_tool("sculta_plate_drawing", args)).isError
        assert set(folder.iterdir()) == before
        import importlib.util
        step_ready = importlib.util.find_spec("cadquery") is not None
        # The final square keeps short straight sides at R2.999. Only R3 is a circle.
        curves = [dict(x=30,y=20,width=40,height=16,depth=5,radius=8),
                  dict(x=30,y=55,width=40,height=24,depth=8,radius=4),
                  dict(x=75,y=40,width=12,height=48,depth=5,radius=6),
                  dict(x=88,y=70,width=6,height=6,depth=3,radius=2.999)]
        circle = dict(x=88,y=10,width=6,height=6,depth=3,radius=3)
        rounded = (await invoke("plate_drawing", **plate_args, holes=[], pockets=curves+[circle],
                                include_models=True, include_step=step_ready)).structuredContent
        area_loss = (4-math.pi)*(8**2*5+4**2*8+6**2*5)
        expected = 100*80*20-40*16*5-40*24*8-12*48*5+area_loss
        expected -= (6*6-(4-math.pi)*2.999**2)*3 + math.pi*3**2*3
        assert rounded["pocket_count"] == 5 and rounded["hole_count"] == 0
        assert math.isclose(rounded["net_volume_mm3"],expected)
        assert math.isclose(rounded["mesh_volume_mm3"],expected,rel_tol=1e-5)
        for bad_name in ("../plate.step", "model.obj", "missing.stp"):
            assert (await client.call_tool("sculta_step_plan", dict(filename=bad_name))).isError
            assert (await client.call_tool("sculta_step_plate", dict(filename=bad_name))).isError
        if step_ready:
            source = Path(rounded["paths"]["step"])
            before = set(folder.iterdir())
            plan = (await invoke("step_plan", filename=source.name, export_csv=False)).structuredContent
            assert plan["faces"] == ["+Z"] and plan["paths"] == {}
            # STEP geometry cannot distinguish a circular pocket from a flat-bottom blind hole.
            blind, = [op for op in plan["operations"] if op["kind"] == "BLIND"]
            assert (blind["u_mm"], blind["v_mm"], blind["diameter_mm"], blind["depth_mm"]) == (88,10,6,3)
            scan = (await invoke("step_plate", filename=source.name, draw=False)).structuredContent
            assert scan["paths"] == {} and set(folder.iterdir()) == before
            assert scan["parameters"]["holes"] == [dict(x=88,y=10,diameter=6,depth=3)]
            assert scan["parameters"]["pockets"] == sorted(curves,key=lambda p:p["y"])
            replay = (await invoke("plate_drawing", **scan["parameters"])).structuredContent
            assert math.isclose(replay["net_volume_mm3"],expected)
            derived = (await invoke("step_plate", filename=source.name)).structuredContent
            assert set(derived["paths"]) == {"pdf","dxf","csv"}
            assert Path(rounded["paths"]["step"]).read_bytes().startswith(b"ISO-10303-21")
            # Both tools would normally write files for this plate. A loose
            # guide curve in the STEP should stop them before any output.
            import cadquery as cq
            plate = cq.importers.importStep(str(source)).val()
            guide = cq.Edge.makeLine((0,0,25), (100,80,25))
            mixed_step = folder / "plate-with-guide.step"
            cq.exporters.export(cq.Compound.makeCompound([plate, guide]), str(mixed_step))
            before = set(folder.iterdir())
            for tool in ("sculta_step_plate", "sculta_step_plan"):
                rejected = await client.call_tool(tool, dict(filename=mixed_step.name))
                assert rejected.isError and "one valid STEP solid" in str(rejected.content)
                assert set(folder.iterdir()) == before
        contours = list(ezdxf.readfile(rounded["paths"]["dxf"]).modelspace())[1:]
        assert [len(e) for e in contours] == [6,8,6,8,4]
        assert contours[-1].dxf.layer == "POCKET_Z3"
        assert all(e.closed and sum(bool(v[4]) for v in e)==4 for e in contours)
        with open(rounded["paths"]["csv"], newline="") as stream:
            rows = list(csv.DictReader(stream))
            assert [float(r["radius_mm"]) for r in rows] == [8,4,6,2.999,3]
            assert rows[-1]["type"] == "POCKET"
        before = set(folder.iterdir())
        for bad in [dict(pockets=[curves[0] | dict(radius=9)],holes=[]),
                    dict(pockets=curves,holes=[dict(x=54,y=20,diameter=8)])]:
            assert (await client.call_tool("sculta_plate_drawing", plate_args | bad)).isError
        assert set(folder.iterdir()) == before
        print("Mechanical parts, flange contours and planetary assembly passed")


async def check_planetary_phases(invoke):
    async def sample(sun, planet, groups, error):
        count = len(groups)
        report = (await invoke("planetary_motion", module=1, width=6, rpm=21,
                               sun_teeth=sun, planet_teeth=planet, planets=count,
                               seconds=1, fps=12, phase_error_deg=error,
                               export_csv=True, video=False)).structuredContent
        with Path(report["csv_path"]).open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == 12*count*2
        for frame in range(12):
            start = frame*count*2
            for i, group in enumerate(groups):
                for j, mate in enumerate(("sun", "ring")):
                    row = rows[start + 2*i + j]
                    ref = rows[start + 2*group + j]
                    assert (int(row["frame"]), row["planet"], row["mate"]) == (frame, f"planet_{i+1}", mate)
                    assert row["interference"] == ref["interference"]
                    assert row["overlap_volume"] == ref["overlap_volume"]
        hits = [row for row in rows if row["interference"] == "1"]
        assert sorted({int(row["frame"]) for row in hits}) == report["interference_frames"]
        if hits:
            top = max(hits, key=lambda row: float(row["overlap_volume"]))
            assert report["worst_interference"]["planet"] == top["planet"]
        else:
            assert report["worst_interference"] is None
        return [float(row["overlap_volume"]) for row in rows[:2*count:2]]

    # Near the cutoff, all three planets must agree whichever way rounding goes.
    edge = await sample(24, 18, [0, 0, 0], 0.22756669560394963)
    assert math.isclose(edge[0], 6e-6, abs_tol=1e-10)
    # Alternate phases can have genuinely different overlaps.
    mixed = await sample(22, 18, [0, 1, 0, 1], 5)
    assert math.isclose(mixed[0], 11.8638963233) and math.isclose(mixed[1], 12.1338635653)
    distinct = await sample(22, 20, [0, 1, 2], 5)
    assert distinct[0] > distinct[1] > distinct[2]


async def check_heightmap_png(folder, compose):
    import zlib
    import numpy as np
    from PIL import Image

    async def sample(path):
        result = await compose([dict(op="base", shape="heightmap", filename=path.name,
                                     dimensions=[3,1,1,4], segments=12)])
        vertices = [tuple(map(float, line.split()[1:]))
                    for line in Path(result["path"]).read_text().splitlines() if line.startswith("v ")]
        # Display order is top to bottom, left to right. Exclude the flat back.
        heights = [z for x, y, z in sorted(vertices, key=lambda p: (-p[1], p[0])) if z > 0]
        return result, np.array(heights)

    path = folder / "terrain.png"
    # Every white stripe is transparent. Interpolating before resolving
    # the color key would turn the stripes into opaque gray relief.
    stripes = np.tile(np.arange(192, dtype=np.uint8) % 2, (128, 1))
    mono = Image.fromarray(stripes*255)
    indexed = Image.fromarray(stripes)
    indexed.putpalette([0, 0, 0, 255, 255, 255])
    for image, key in [(mono, 255), (mono.convert("RGB"), (255, 255, 255)), (indexed, 1)]:
        image.save(path, transparency=key)
        result, heights = await sample(path)
        assert math.isclose(result["volume"], 3) and np.all(heights == 1)

    # Opaque indexed and bilevel PNGs must average the same fine detail as L.
    mono.save(path)
    _, expected = await sample(path)
    assert np.all((expected > 2.8) & (expected < 3.2))
    for image in (indexed, mono.convert("1")):
        image.save(path)
        _, heights = await sample(path)
        np.testing.assert_array_equal(heights, expected)

    # A palette can store fractional alpha for individual entries.
    indexed.save(path, transparency=bytes([255, 128]))
    _, heights = await sample(path)
    rgba = mono.convert("RGBA")
    rgba.putalpha(Image.fromarray(255 - stripes*127))
    rgba.save(path)
    _, expected = await sample(path)
    np.testing.assert_array_equal(heights, expected)

    # Pillow writes L as 8-bit. Pack two unfiltered rows of alternating
    # black and transparent gray samples to exercise lower PNG bit depths.
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))

    for bits, key, row in [(1, 1, b"\x55"), (2, 2, b"\x22"*2), (4, 10, b"\x0a"*4)]:
        header = struct.pack(">IIBBBBB", 8, 2, bits, 0, 0, 0, 0)
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                         + chunk(b"tRNS", struct.pack(">H", key))
                         + chunk(b"IDAT", zlib.compress((b"\0"+row)*2)) + chunk(b"IEND", b""))
        _, heights = await sample(path)
        assert np.all(heights == 1)

    levels = np.array([[512, 32767, 32768, 65535]]*2, dtype=np.uint16)
    Image.fromarray(levels).save(path)
    result, heights = await sample(path)
    expected = 1 + 4*levels.astype(float)/65535
    np.testing.assert_allclose(heights, expected.ravel(), rtol=1e-12)
    assert math.isclose(result["volume"], sum((expected[0, :-1] + expected[0, 1:])/2))

    # Use Pillow's native PNG mode for this version when writing transparency.
    exif = Image.Exif()
    exif[274] = 6
    marked = folder / "terrain-oriented.png"
    with Image.open(path) as image:
        image.save(marked, transparency=32768, exif=exif)
    _, heights = await sample(marked)
    expected[levels == 32768] = 1
    np.testing.assert_allclose(heights, np.rot90(expected, -1).ravel(), rtol=1e-12)

    # A steep edge can overshoot both ends during bicubic downsampling.
    step = np.full((128, 192), 65535, dtype=np.uint16)
    step[:, 96:] = 0
    Image.fromarray(step).save(path)
    result, heights = await sample(path)
    assert len(heights) == 8*12 and heights.min() == 1 and heights.max() == 5
    assert math.isclose(result["volume"], 9, rel_tol=1e-6)

    # A transparent region must contribute exactly like black during resizing.
    step[:, 96:] = 32768
    Image.fromarray(step).save(path)
    with Image.open(path) as image:
        image.save(marked, transparency=32768)
    _, masked = await sample(marked)
    np.testing.assert_allclose(masked, heights, rtol=1e-12)


async def check_parametric_precision(client, folder, inspect):
    def design(shape, value, factor, offset):
        binding = dict(step=0, field="dimensions", index=1, parameter="size",
                       factor=factor, offset=offset)
        return dict(steps=[dict(op="base", shape=shape, dimensions=[2, 1, 4])],
                    values={"size": value}, bindings=[binding])

    async def build(recipe, **options):
        reply = await client.call_tool("sculta_parametric", dict(design=recipe, **options))
        assert not reply.isError, reply.content
        return reply.structuredContent

    # Both expressions give a pointed cone. Binary multiplication left a
    # tiny positive or negative radius and caused two different rejections.
    first = await build(design("cone", 3, .1, -.3))
    second = await build(design("cone", .7, 3, -2.1))
    for cone in (first, second):
        vertices = [tuple(map(float, line.split()[1:]))
                    for line in Path(cone["path"]).read_text().splitlines() if line.startswith("v ")]
        assert [p for p in vertices if p[2] == 2] == [(0, 0, 2)]

    # A genuinely nonzero radius below the CLI minimum must not snap to zero.
    before = set(folder.iterdir())
    for value in (3.000000001, 2.999999999):
        request = dict(design=first["recipe"], changes={"size": value})
        assert (await client.call_tool("sculta_parametric", request)).isError
    assert set(folder.iterdir()) == before

    # Rounding the product before the offset changed 0.0002 to 0.000244140625.
    box = await build(design("box", 1.0000000000000002, 1e12, -1e12))
    replay = await build(box["recipe"])
    changed = await build(box["recipe"], changes={"size": 1.0000000000000004}, format="stl")
    stl_width, = struct.unpack("<f", struct.pack("<f", .0004))
    for model, width in [(box, .0002), (replay, .0002), (changed, stl_width)]:
        saved = await inspect(Path(model["path"]).name)
        assert saved["dimensions_xyz"] == model["dimensions_xyz"] == [2, width, 4]
        assert saved["solid_check_passed"] and math.isclose(saved["volume"], 8*width)
        assert math.isclose(model["volume"], saved["volume"])


async def check_bolt_precision(client, invoke, folder):
    import numpy as np
    import trimesh

    async def check(diameter, length, outer, fmt):
        result = (await invoke("fastener", kind="bolt", diameter=diameter, length=length,
                               outer=outer, format=fmt)).structuredContent
        mesh = trimesh.load_mesh(result["path"], process=fmt == "stl")
        assert mesh.is_watertight and mesh.is_winding_consistent
        assert mesh.body_count == 1 and mesh.euler_number == 2 and not result["threaded"]
        tol = 1e-6 if fmt == "stl" else 1e-12
        height = .65*diameter
        np.testing.assert_allclose(mesh.bounds[:, 2], [-length, height], rtol=tol)
        assert math.isclose(mesh.extents[1], outer, rel_tol=tol)
        shaft_area = 96 * math.sin(math.tau/96) * diameter**2 / 8
        expected = math.sqrt(3)*outer**2/2 * height + shaft_area*length
        assert math.isclose(result["volume"], expected, rel_tol=tol)
        assert math.isclose(mesh.volume, expected, rel_tol=tol)

        # A closed mesh can still have the shank touching or crossing a flat.
        # Check every shank vertex against all six edges of the saved underside.
        xy = mesh.vertices[mesh.vertices[:, 2] == 0, :2]
        assert len(xy) == 96+6
        ordered = xy[np.argsort(np.linalg.norm(xy, axis=1))]
        shaft, corners = ordered[:96], ordered[96:]
        np.testing.assert_allclose(np.linalg.norm(shaft, axis=1), diameter/2, rtol=tol)
        np.testing.assert_allclose(np.linalg.norm(corners, axis=1), outer/math.sqrt(3), rtol=tol)
        corners = corners[np.argsort(np.arctan2(corners[:, 1], corners[:, 0]))]
        for a, b in zip(corners, np.roll(corners, -1, axis=0)):
            dx, dy = b-a
            u, v = (shaft-a).T
            assert np.all(dx*v > dy*u)

    await check(8, 30, 8+1e-11, "obj")
    for fmt in ("obj", "stl"):
        await check(8, 30, 13, fmt)
        await check(1.8, 6, 1.8000002, fmt)
        await check(.0002, 1e5, .0002001, fmt)
    # The old union passed the solid check even when four inclined flats
    # cut into the shank. A wider head can still lose only the sloping gap.
    before = set(folder.iterdir())
    for diameter, outer in [(8, 8+1e-11), (1.8, 1.8+1e-12), (1.8, 1.80000005)]:
        failed = await client.call_tool("sculta_fastener", dict(
            kind="bolt", diameter=diameter, length=30, outer=outer, format="stl"))
        assert failed.isError and "OBJ" in str(failed.content)
        assert set(folder.iterdir()) == before


async def check_nut_precision(client, invoke, folder):
    import trimesh

    async def check(diameter, length, outer, fmt):
        result = (await invoke("fastener", kind="nut", diameter=diameter, length=length,
                               outer=outer, format=fmt)).structuredContent
        path = Path(result["path"])
        # Keep the original OBJ connectivity. STL stores individual triangle
        # corners, so merge those before checking the through hole.
        mesh = trimesh.load_mesh(path, process=fmt == "stl")
        assert mesh.is_watertight and mesh.is_winding_consistent
        assert mesh.body_count == 1 and mesh.euler_number == 0, (mesh.body_count, mesh.euler_number)
        assert result["threaded"] is False
        tol = 1e-6 if fmt == "stl" else 1e-12
        assert math.isclose(mesh.extents[1], outer, rel_tol=tol)
        assert math.isclose(mesh.extents[2], length, rel_tol=tol)
        bore_area = 96 * math.sin(math.tau/96) * diameter**2 / 8
        expected = (math.sqrt(3)*outer**2/2 - bore_area) * length
        assert math.isclose(result["volume"], expected, rel_tol=tol)
        assert math.isclose(mesh.volume, expected, rel_tol=tol)

    # The cut used to split into six closed pieces with nearly identical
    # total volume, or open one flat on a long, narrow nut.
    await check(8, 30, 8 + 1e-11, "obj")
    for fmt in ("obj", "stl"):
        await check(8, 6, 13, fmt)
        await check(.0002, 1e5, .0002001, fmt)

    # STL rounding can close the gap along Y or push the bore across a
    # sloping flat while still leaving clearance along Y.
    await check(1.8, 6, 1.80000005, "obj")
    await check(1.8, 6, 1.8000002, "stl")
    before = set(folder.iterdir())
    for diameter, outer in [(8, 8 + 1e-7), (1.8, 1.80000005)]:
        failed = await client.call_tool("sculta_fastener", dict(
            kind="nut", diameter=diameter, length=6, outer=outer, format="stl"))
        assert failed.isError and "OBJ" in str(failed.content)
        assert set(folder.iterdir()) == before


async def check_washer_precision(client, invoke, folder):
    import numpy as np
    import trimesh

    async def check(diameter, length, outer, fmt):
        result = (await invoke("fastener", kind="washer", diameter=diameter, length=length,
                               outer=outer, format=fmt)).structuredContent
        mesh = trimesh.load_mesh(result["path"], process=fmt == "stl")
        assert mesh.is_watertight and mesh.is_winding_consistent
        assert mesh.body_count == 1 and mesh.euler_number == 0 and not result["threaded"]
        assert result["vertices"] == 384 and result["triangles"] == 768
        tol = 1e-7 if fmt == "stl" else 1e-14
        np.testing.assert_allclose(mesh.bounds[:, 2], [-length/2, length/2], rtol=tol)
        # Pair the saved corners by angle on each face. The outside dimensions
        # and total volume alone can conceal local variations in the wall.
        limit = 1 - math.cos(math.pi/96)
        for sign in (-1, 1):
            xy = mesh.vertices[sign*mesh.vertices[:, 2] > 0, :2]
            angle = np.arctan2(xy[:, 1], xy[:, 0])
            radii = np.linalg.norm(xy[np.argsort(angle)], axis=1).reshape(96, 2)
            radii.sort(axis=1)
            assert np.allclose(radii, [diameter/2, outer/2], rtol=tol, atol=0)
            np.testing.assert_allclose(radii[:, 1]-radii[:, 0], (outer-diameter)/2, rtol=limit)
        volume = 96 * math.sin(math.tau/96) * (outer-diameter)*(outer+diameter)*length/8
        assert math.isclose(result["volume"], volume, rel_tol=limit if fmt == "stl" else 1e-8)
        assert math.isclose(mesh.volume, result["volume"], rel_tol=1e-8)

    for fmt in ("obj", "stl"):
        await check(8.4, 1.6, 16, fmt)
        await check(8, .125, 8.001, fmt)
        # A valid washer below the CLI pipe's absolute wall thickness limit.
        await check(.0003, .0002, .000301, fmt)

    # The first STL kept all 384 vertices but changed the wall by up to 13%.
    # The second has exact axis dimensions but distorted oblique corners.
    # In the third, rounding would merge the two rings.
    for outer in (8.000003, 8 + 2**-13, 8.0000001):
        await check(8, .125, outer, "obj")
        before = set(folder.iterdir())
        failed = await client.call_tool("sculta_fastener", dict(
            kind="washer", diameter=8, outer=outer, length=.125, format="stl"))
        assert failed.isError and "OBJ" in str(failed.content)
        assert set(folder.iterdir()) == before

    before = set(folder.iterdir())
    for outer in (8, math.nextafter(8, 9)):
        failed = await client.call_tool("sculta_fastener", dict(
            kind="washer", diameter=8, outer=outer, length=.125, format="obj"))
        assert failed.isError and set(folder.iterdir()) == before


async def check_coupling_precision(client, invoke, folder):
    async def check(outer, length, a, b, fmt):
        model = (await invoke("coupling", outer=outer, length=length, bore_a=a, bore_b=b,
                              format=fmt)).structuredContent
        path = Path(model["path"])
        report = (await invoke("inspect", filename=path.name)).structuredContent
        assert report["solid_check_passed"] and report["dimensions_xyz"][2] == length
        if fmt == "stl":
            points = {face[i:i+3] for face in struct.iter_unpack("<12x9f2x", path.read_bytes()[84:])
                      for i in (0, 3, 6)}
        else:
            points = {tuple(map(float, line.split()[1:]))
                      for line in path.read_text().splitlines() if line.startswith("v ")}
        # Check each end and the shoulder independently. A closed mesh with
        # the expected total length can still have lost its step.
        rings = {-length/2: (a, outer), length/2: (b, outer)}
        if a != b:
            rings[0] = sorted((a, b))
        assert {z for _, _, z in points} == set(rings)
        for z, (inner, rim) in rings.items():
            diameters = sorted(2*math.hypot(x, y) for x, y, h in points if h == z)
            assert len(diameters) == 192
            for actual, expected in zip(diameters, [inner]*96 + [rim]*96):
                assert math.isclose(actual, expected, rel_tol=1e-7 if fmt == "stl" else 1e-14)
        volume = 96*math.sin(math.tau/96)*length/16 * ((outer-a)*(outer+a) + (outer-b)*(outer+b))
        assert math.isclose(report["volume"], volume, rel_tol=1e-6)
        assert math.isclose(model["volume"], report["volume"])

    for fmt in ("obj", "stl"):
        for a, b in [(10, 12), (12, 10), (10, 10)]:
            await check(24, 35, a, b, fmt)
        # Both small features are representable even in float32.
        await check(1, 1e5, .0002, .0002001, fmt)
        await check(.001, 1e5, .0009999, .0005, fmt)

    for a, b in [(24-1e-11, 10), (10, 24-1e-11), (10, 10+1e-11)]:
        await check(24, 35, a, b, "obj")
        before = set(folder.iterdir())
        rejected = await client.call_tool("sculta_coupling",
            dict(outer=24, length=35, bore_a=a, bore_b=b, format="stl"))
        assert rejected.isError and "OBJ" in str(rejected.content), rejected.content
        assert set(folder.iterdir()) == before

    before = set(folder.iterdir())
    for a, b in [(24, 10), (10, 25)]:
        rejected = await client.call_tool("sculta_coupling",
            dict(outer=24, length=35, bore_a=a, bore_b=b))
        assert rejected.isError and set(folder.iterdir()) == before


async def check_bearing_precision(client, invoke, folder):
    import numpy as np
    import trimesh

    async def check(outer, bore, width, balls, fmt, sides=96):
        model = (await invoke("bearing", outer=outer, bore=bore, width=width, balls=balls,
                              format=fmt)).structuredContent
        mesh = trimesh.load_mesh(model["path"], process=fmt == "stl")
        assert mesh.is_watertight and mesh.is_winding_consistent
        assert mesh.body_count == balls+2 and model["ball_count"] == balls
        parts = mesh.split(only_watertight=False)
        inner, rim = sorted((p for p in parts if p.euler_number == 0), key=lambda p: p.extents[0])
        spheres = [p for p in parts if p.euler_number == 2]
        assert len(spheres) == balls and all(p.volume > 0 for p in parts)
        tol = outer * (1e-7 if fmt == "stl" else 1e-13)
        mid, gap = (outer+bore)/4, (outer-bore)/4
        radius = min(.46*gap, .44*width, .9*mid*math.sin(math.pi/balls))
        assert math.isclose(model["ball_diameter"], 2*radius)
        np.testing.assert_allclose(mesh.extents, [outer, outer, width], atol=tol, rtol=0)
        radii = np.linalg.norm(inner.vertices[:, :2], axis=1)
        np.testing.assert_allclose([radii.min(), radii.max()], [bore/2, mid-gap/2], atol=tol, rtol=0)

        # Check each ball against its expected center, independent of mesh ordering.
        seen = set()
        for ball in spheres:
            x, y, _ = ball.bounds.mean(axis=0)
            i = round(math.atan2(y, x)*balls/math.tau) % balls
            seen.add(i)
            angle = math.tau*i/balls
            center = (mid*math.cos(angle), mid*math.sin(angle), 0)
            distances = np.linalg.norm(ball.vertices-center, axis=1)
            np.testing.assert_allclose(distances, radius, atol=tol, rtol=0)
        assert len(seen) == balls

        # Separate indices alone could hide intersecting shells. Measure the
        # distance from the origin to every actual edge of the outer bore.
        xy = rim.vertices[rim.vertices[:, 2] > 0, :2]
        hole = xy[np.linalg.norm(xy, axis=1) < mid+gap*.75]
        assert len(hole) == sides
        np.testing.assert_allclose(np.linalg.norm(hole, axis=1), mid+gap/2, atol=tol, rtol=0)
        xx, yy = hole[np.argsort(np.arctan2(hole[:, 1], hole[:, 0]))].T
        dx, dy = np.roll(xx, -1)-xx, np.roll(yy, -1)-yy
        assert np.min((xx*dy-yy*dx)/np.hypot(dx, dy)) > mid+radius+tol

    for fmt in ("obj", "stl"):
        # Two of the 47 balls previously fused with the outer ring.
        await check(20.26771, 19.73229, 1, 47, fmt, sides=192)
        # The nominal gap clears 96 facets by only 1e-6 before STL rounding.
        await check(20.26956, 19.73044, 1, 8, fmt, sides=192)
        await check(32, 12, 10, 8, fmt)
        await check(32, 12, 10, 48, fmt)
        await check(12, 2, .25, 3, fmt)
        await check(.0002, .000194, .00012, 8, fmt)
    before = set(folder.iterdir())
    for bore in (20, 19.999):
        rejected = await client.call_tool("sculta_bearing", dict(outer=20, bore=bore, width=1))
        assert rejected.isError and set(folder.iterdir()) == before
        if bore < 20:
            assert "Radial gap" in str(rejected.content)


async def check_flange_precision(client, invoke, folder):
    large = dict(outer=100000, bore=10000, thickness=5, bolt_circle=80000, holes=4)
    before = set(folder.iterdir())
    # At X=40000 a 0.05 hole shrank to 0.046875 in STL. A 1.0 hole kept
    # both axis spans but lost precision at intermediate angles.
    for diameter in (.05, 1):
        rejected = await client.call_tool("sculta_flange",
            dict(large, hole_diameter=diameter, format="stl"))
        assert rejected.isError and "STL precision" in str(rejected.content), rejected.content
        assert "OBJ" in str(rejected.content)

    # A closed mesh can lose the bore, keep only a few corners of it,
    # or join it to the bolt holes through a vanishingly thin wall.
    for args in [
        dict(outer=10000, bore=1e-8, thickness=5, bolt_circle=40, hole_diameter=5, holes=4),
        dict(outer=10000, bore=1e-7, thickness=5, bolt_circle=40, hole_diameter=5, holes=4),
        dict(outer=80, bore=54-1e-11, thickness=8, bolt_circle=60, hole_diameter=6, holes=6),
    ]:
        rejected = await client.call_tool("sculta_flange", args)
        assert rejected.isError and "Flange" in str(rejected.content), rejected.content
    assert set(folder.iterdir()) == before

    # The same small holes are representable in OBJ, or in STL closer to the axis.
    obj = (await invoke("flange", **large, hole_diameter=.05)).structuredContent
    points = [tuple(map(float, line.split()[1:]))
              for line in Path(obj["path"]).read_text().splitlines() if line.startswith("v ")]
    for z in (-2.5, 2.5):
        rim = [(x,y) for x,y,h in points if h == z and math.hypot(x-40000,y) < .1]
        assert len(rim) >= 48
        for axis in zip(*rim):
            assert math.isclose(max(axis)-min(axis), .05, abs_tol=1e-10)
    stl = (await invoke("flange", outer=80, bore=0, thickness=5, bolt_circle=60,
                        hole_diameter=.05, holes=7, format="stl")).structuredContent
    cut = await invoke("section", filename=Path(stl["path"]).name, offset=0)
    assert cut.structuredContent["contours"] == 8


async def check_four_bar_precision(invoke):
    async def cycle(**args):
        result = (await invoke("four_bar", fps=12, seconds=1, video=False, **args)).structuredContent
        with Path(result["csv_path"]).open(newline="") as source:
            rows = [{k:float(v) for k,v in row.items()} for row in csv.DictReader(source)]
        return result, rows

    # With equal links the joint lies on the perpendicular bisector of the
    # segment from the crank pin to the nearly coincident output pivot.
    g, r, length = 65536., 65536. - 2**-23, 70000.
    for branch, sign, angle in [("left", 1, -1e-12), ("right", -1, 2**-21)]:
        _, rows = await cycle(ground=g, crank=r, coupler=length, output=length,
                              trace_fraction=.25, branch=branch, start_deg=angle)
        row = rows[0]
        theta = math.radians(angle)
        x, y = r*math.cos(theta), r*math.sin(theta)
        gap = (g-r) + 2*r*math.sin(theta/2)**2
        distance = math.hypot(gap, y)
        h = sign*math.sqrt(length**2 - (distance/2)**2)
        u, v = (g+x)/2 + h*y/distance, y/2 + h*gap/distance
        assert row["crank_deg"] == angle
        assert math.dist((row["joint_x"], row["joint_y"]), (u, v)) < 1e-8
        assert math.dist((row["trace_x"], row["trace_y"]), (.75*x+.25*u, .75*y+.25*v)) < 1e-8
        assert math.isclose(row["output_deg"], math.degrees(math.atan2(v, u-g)), abs_tol=1e-10)

    # The second frame crosses the line of centers. Rounding the pivot
    # distance first can give all three adjacent frames the same angle.
    for center in (0, 180):
        result, rows = await cycle(ground=49152, crank=16384, coupler=49152, output=16384+2**-23,
                                   start_deg=center-2**-20, rpm=2**-19)
        angles = [row["transmission_deg"] for row in rows]
        assert angles[0] > angles[1] < angles[2]
        assert result["sampled_min_transmission_deg"] == angles[1]
        assert result["min_transmission_seconds"] == 1/12

    # Law of cosines at zero degrees, with a short output link.
    g, r, o = 50000., .0002, .0005
    _, rows = await cycle(ground=g, crank=r, coupler=g, output=o)
    out = math.acos((r*(2*g-r)-o*o)/(2*(g-r)*o))
    transmission = math.acos((r*(2*g-r)+o*o)/(2*g*o))
    assert math.isclose(rows[0]["output_deg"], math.degrees(out), rel_tol=1e-12)
    assert math.isclose(rows[0]["transmission_deg"], math.degrees(transmission), rel_tol=1e-12)


async def check_cam_precision(invoke):
    async def cycle(start, rpm, hold=60):
        result = (await invoke("cam", base_radius=20, lift=10, start_deg=start,
                               rpm=rpm, high_dwell_deg=hold, seconds=1, fps=12,
                               video=False)).structuredContent
        with Path(result["csv_path"]).open(newline="") as source:
            rows = [{k:float(v) for k,v in row.items()} for row in csv.DictReader(source)]
        return result, rows

    # Near either low endpoint the leading terms of travel, slope and
    # second derivative are cubic, quadratic and linear in the angular offset.
    d = 2**-26
    beta = math.radians(120)
    for start, offset, direction, rpm, hold in [
        (d, d, 1, 60, 60), (300-d, d, -1, 60, 60),
        (-1e-15, 1e-15, -1, -60, 120),  # Return ends at the cycle boundary.
    ]:
        _, rows = await cycle(start, rpm, hold)
        row = rows[0]
        x = math.tau*offset/120
        slope = direction*10*x**2/(2*beta)
        omega = math.tau*rpm/60
        assert math.isclose(row["displacement"], 10*x**3/(6*math.tau), rel_tol=1e-12)
        assert math.isclose(row["velocity"], slope*omega, rel_tol=1e-12)
        assert math.isclose(row["acceleration"], 10*math.tau*x*(omega/beta)**2, rel_tol=1e-12)
        assert math.isclose(row["pressure_deg"], math.degrees(math.atan(abs(slope)/20)), rel_tol=1e-12)

    result, rows = await cycle(0, d)
    assert all(a["pressure_deg"] < b["pressure_deg"] for a, b in zip(rows, rows[1:]))
    assert result["peak_seconds"] == rows[-1]["seconds"]


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check_cylinder_reuse(Path(folder))
        asyncio.run(exercise(Path(folder).resolve()))
