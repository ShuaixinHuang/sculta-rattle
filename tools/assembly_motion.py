"""Sample one rigid body's world-space motion against a static assembly."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math

import numpy as np
from PIL import Image, ImageDraw

from assembly import check_pair


def diagnostic(first, second, overlap, frame):
    """Orthographic silhouettes. Draw the real 3D intersection last, even if hidden."""
    meshes = [solid.to_mesh64() for solid in (first, second, overlap)]
    points = [np.asarray(m.vert_properties[:, :3]) for m in meshes]
    bounds = np.asarray([solid.bounding_box() for solid in (first, second)])
    center = (bounds[:, :3].min(0) + bounds[:, 3:].max(0)) / 2
    scale = 324 / np.max(bounds[:, 3:].max(0) - bounds[:, :3].min(0))
    image = Image.new("RGB", (1080, 416), "#101827")
    draw = ImageDraw.Draw(image)
    colors = ["#64748b", "#38bdf8", "#ff404d"]
    for i, (x, y) in enumerate([(0, 1), (0, 2), (1, 2)]):
        draw.text((360*i+12, 10), "XYZ"[x]+"XYZ"[y], fill="white")
        for mesh, xyz, color in zip(meshes, points, colors):
            xy = (xyz-center)[:, [x, y]] * [scale, -scale] + [360*i+180, 202]
            for face in xy[mesh.tri_verts]:
                draw.polygon(face.ravel().tolist(), fill=color)
        draw.rectangle((360*i+12, 388, 360*i+24, 400), fill=colors[i])
        draw.text((360*i+32, 388), ["Fixed", "Moving", "Overlap"][i], fill="white")
    draw.text((874, 388), f"Sample {frame}", fill="white")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def sweep(placed, moving, travel, rotation, pivot, samples, tolerance):
    if moving not in placed:
        raise ValueError("moving must name an assembly instance")
    source = placed[moving]["solid"]
    fixed = {k: v for k, v in placed.items() if k != moving}
    work = sum(source.num_tri()+v["solid"].num_tri() for v in fixed.values())
    if samples*work > 5_000_000:
        raise ValueError("Reduce samples, mesh detail or part count (5M pair-triangles limit)")
    origin = np.asarray(pivot, dtype=float)
    travel = np.asarray(travel, dtype=float)
    rotation = np.asarray(rotation, dtype=float)
    rotating = np.any(rotation)
    if rotating:
        local = source.translate((-origin).tolist())
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["sample", "fraction", "moving", "fixed", "status", "overlap_volume"])
    peak = first_hit = None
    hits = 0
    for index in range(samples):
        t = index / (samples-1)
        if not index:
            solid = source
        elif rotating:
            delta = travel*t
            shift = origin + delta
            solid = local.rotate((rotation*t).tolist()).translate(shift.tolist())
            # A distant pivot can round away a small stroke. Restore the
            # lost part of the sum after the large translations cancel.
            residual = [math.fsum((p, d, -s)) for p, d, s in zip(origin, delta, shift)]
            if any(residual):
                solid = solid.translate(residual)
        else:
            solid = source.translate((travel*t).tolist())
        current = dict(solid=solid, bounds=np.asarray(solid.bounding_box()).reshape(2, 3))
        hit = False
        for name, other in fixed.items():
            pair, geometry = check_pair(moving, current, name, other, tolerance)
            volume = pair["overlap_volume"]
            writer.writerow([index, t, moving, name, pair["status"], volume])
            if pair["status"] != "interference":
                continue
            hit = True
            event = dict(sample=index, fraction=t, **pair)
            if first_hit is None:
                first_hit = event
            if peak is None or volume > peak["overlap_volume"]:
                peak = event
                peak_geometry = geometry
        hits += hit
    report = dict(samples=samples, interfering_samples=hits, first_interference=first_hit,
                  worst_interference=peak)
    png = None
    if peak:
        offset, pose, obstacle, overlap = peak_geometry
        bounds = np.asarray(overlap.bounding_box()).reshape(2, 3)
        peak["bounds"] = (bounds + offset).tolist()
        png = diagnostic(obstacle, pose, overlap, peak["sample"])
    return report, stream.getvalue().encode(), png
