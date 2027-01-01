"""Measure analytic STEP export, six-face inventory and plate recognition."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from pathlib import Path
import runpy
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import cadquery as cq


CURRENT = Path(__file__).resolve().parents[1] / "tools" / "plate_drawing.py"
DIMS = (180, 135, 24)


def features(module, mixed):
    hole, pocket = module["Hole"], module["Pocket"]
    centers = [dict(x=25+45*i, y=25+45*j) for j in range(3) for i in range(4)]
    items = [hole(**p, diameter=8) for p in centers]
    if mixed:
        items[1:11] = [
            hole(**centers[1], diameter=6, depth=8),
            hole(**centers[2], diameter=10, outer=20, recess="counterbore", recess_depth=5),
            hole(**centers[3], diameter=6, outer=14, recess="countersink", recess_depth=4, depth=15),
            pocket(**centers[4], width=24, height=12, depth=4, radius=6),
            pocket(**centers[5], width=12, height=32, depth=8, radius=6),
            pocket(**centers[6], width=16, height=16, depth=5, radius=8),
            pocket(**centers[7], width=22, height=18, depth=5, radius=3),
            pocket(**centers[8], width=28, height=14, depth=7),
            hole(**centers[9], diameter=7, depth=12, recess="counterbore", outer=12, recess_depth=6),
            hole(**centers[10], diameter=6, outer=22, recess="countersink", recess_depth=8),
        ]
    module["validate"](*DIMS, items, None)
    return items


def benchmark(paths, folder, mixed):
    versions = []
    for path in paths:
        module = runpy.run_path(str(path))
        versions.append((path, module, features(module, mixed), []))

    # Feed both readers exactly the same STEP file for every iteration.
    _, first, cuts, _ = versions[0]
    source = folder/"source.step"
    source.write_bytes(first["step_bytes"](*DIMS, cuts))
    reference = cq.importers.importStep(str(source)).val()
    expected = None
    for trial in range(6):
        for path, module, cuts, times in (versions if trial % 2 == 0 else reversed(versions)):
            start = perf_counter()
            data = module["step_bytes"](*DIMS, cuts)
            exported = perf_counter()
            plan = module["face_plan"](source)
            planned = perf_counter()
            dims, origin, found = module["recognize"](source)
            end = perf_counter()
            if trial:  # Exclude warm-up and the comparisons below.
                times.append((exported-start, planned-exported, end-planned))
            result = plan, dims, origin, [h.model_dump() for h in found]
            if expected is None:
                expected = result
            if result != expected or len(plan["operations"]) != len(cuts) or len(found) != len(cuts):
                raise ValueError(f"STEP inventory or recovered dimensions differ for {path}")
            candidate = folder/"candidate.step"
            candidate.write_bytes(data)
            part = cq.importers.importStep(str(candidate)).val()
            for a, b in ((reference, part), (part, reference)):
                diff = a.cut(b)
                if not diff.isValid() or diff.Solids():
                    raise ValueError(f"STEP solids differ for {path}")
    print("12 mixed features" if mixed else "12 through holes")
    for path, _, _, times in versions:
        export, plan, recognize = [1000*median(t) for t in zip(*times)]
        print(f"{path}: export {export:.1f} ms, plan {plan:.1f} ms, recognize {recognize:.1f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Previous tools/plate_drawing.py")
    args = parser.parse_args()
    paths = [args.baseline, CURRENT] if args.baseline else [CURRENT]
    with TemporaryDirectory() as tmp:
        for mixed in (False, True):
            benchmark(paths, Path(tmp), mixed)
