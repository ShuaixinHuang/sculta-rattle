"""Run with python3 tests/step_faces.py after installing STEP dependencies."""
import sys
import tempfile
from pathlib import Path

import cadquery as cq

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from plate_drawing import face_plan


def check(path, solid):
    cq.exporters.export(solid.translate((10,20,30)), str(path))
    return face_plan(path)


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)/"test.step"
    stock = cq.Solid.makeBox(160,100,40)
    assert check(path, stock)["faces"] == []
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
