"""Run with python3 tests/step_faces.py after installing STEP dependencies."""
import sys
import tempfile
from pathlib import Path

import cadquery as cq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from plate_drawing import Hole, Pocket, face_plan, recognize, step_bytes, validate


def check(path, solid):
    cq.exporters.export(solid.translate((10,20,30)), str(path))
    return face_plan(path)


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)/"test.step"
    stock = cq.Solid.makeBox(160,100,40)
    assert check(path, stock)["faces"] == []
    # Assembly export preserves both groups and their relative placements.
    holder = cq.Assembly(name="holder").add(stock, name="plate", loc=cq.Location((1,2,3)))
    assembly = cq.Assembly(name="base").add(holder, name="nested", loc=cq.Location((9,18,27)))
    assembly.export(str(path))
    assert face_plan(path)["faces"] == []
    assert recognize(path) == ([160,100,40], [10,20,30], [])

    # A separate shell, surface or curve must never disappear from a result.
    group = cq.Compound.makeCompound
    other = cq.Solid.makeBox(5,6,7,(10,20,50))
    for extra in (other.Shells()[0], other.Faces()[0], other.Wires()[0],
                  other.Edges()[0], other.Vertices()[0], other):
        cq.exporters.export(group([stock, group([extra])]), str(path))
        for analyze in (recognize, face_plan):
            try:
                analyze(path)
            except ValueError as exc:
                assert "one valid STEP solid" in str(exc), exc
            else:
                raise AssertionError(f"{analyze.__name__} ignored a separate {extra.ShapeType()}")

    part = stock.cut(cq.Solid.makeCylinder(4,40,(75,50,0)))
    for i,(point,direction) in enumerate([
        ((110,70,0),(0,0,1)), ((30,25,40),(0,0,-1)),
        ((160,40,20),(-1,0,0)), ((0,60,20),(1,0,0)),
        ((55,100,20),(0,-1,0)), ((95,0,20),(0,1,0))
    ]):
        part = part.cut(cq.Solid.makeCylinder(4,10,point,direction))
        if i == 0:
            assert check(path,part)["faces"] == ["-Z"]
    result = check(path,part)
    rows = result["operations"]
    assert len(rows) == 7 and len(result["faces"]) == 6
    through, = [r for r in rows if r["kind"] == "THRU"]
    assert through["possible_faces"] == "+Z -Z"
    assert {(r["face"],r["u_mm"],r["v_mm"]) for r in rows if r["kind"] == "BLIND"} == {
        ("+Z",30,25),("-Z",50,70),("+X",40,20),("-X",40,20),("+Y",105,20),("-Y",95,20)}
    assert next(r for r in rows if r["face"] == "-Z")["origin_x_mm"] == 170
    try:
        check(path,part.cut(cq.Solid.makeCylinder(3,100,(75,0,20),(0,1,0))))
    except ValueError:
        pass
    else:
        raise AssertionError("Crossing holes accepted")

    # Reopen an exported plate with independent cuts of several kinds.
    # The first hole and shallow pocket have just 0.001 mm clearance.
    dims = (160, 100, 40)
    features = [
        Hole(x=20, y=20, diameter=20),
        Hole(x=80, y=20, diameter=6, depth=39.999),
        Hole(x=110, y=20, diameter=8, recess="counterbore", outer=18, recess_depth=4),
        Hole(x=140, y=20, diameter=6, depth=14, recess="countersink", outer=12, recess_depth=3),
        Pocket(x=40.001, y=20, width=20, height=16, radius=3, depth=.001),
        Pocket(x=30, y=60, width=40, height=12, radius=6, depth=8),
        Pocket(x=85, y=60, width=12, height=40, radius=6, depth=5),
        Pocket(x=130, y=60, width=24, height=16, depth=4),
    ]
    validate(*dims, features, None)
    path.write_bytes(step_bytes(*dims, features))
    sizes, origin, recovered = recognize(path)
    assert sizes == list(dims) and origin == [0, 0, 0] and recovered == features
    plan = face_plan(path)
    rows = plan["operations"]
    assert plan["faces"] == ["+Z"] and len(rows) == len(features)
    for row, feature in zip(rows, sorted(features, key=lambda h: (h.y, h.x))):
        assert (row["kind"], row["u_mm"], row["v_mm"]) == (feature.kind(), feature.x, feature.y)
        assert row["depth_mm"] == (feature.depth or dims[2])
        assert row["possible_faces"] == ("+Z -Z" if feature.kind() == "THRU" else "+Z")
        for key in ("diameter", "outer", "recess_depth", "width", "height", "radius"):
            assert row[key+"_mm"] == getattr(feature, key, None), (row, key)

    # A displaced counterbore has the same bounds, radii and removed volume
    # as a concentric one. Only the solid comparison catches the offset.
    offset = stock.cut(cq.Solid.makeCylinder(4, 40, (40, 30, 0)))
    offset = offset.cut(cq.Solid.makeCylinder(8, 5, (41, 30, 35)))
    cq.exporters.export(offset, str(path))
    for analyze in (face_plan, recognize):
        try:
            analyze(path)
        except ValueError as exc:
            assert "Unsupported" in str(exc) or "differs from STEP" in str(exc), exc
        else:
            raise AssertionError(f"{analyze.__name__} accepted an off-center counterbore")
