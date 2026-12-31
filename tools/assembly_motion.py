"""Sample one rigid body's world-space motion against a static assembly."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
from decimal import Decimal, localcontext
import io
from math import factorial

import numpy as np
from PIL import Image, ImageDraw

from assembly import check_pair, local_frame

_PI = Decimal("3.1415926535897932384626433832795028841971693993751")
_POSE_PRECISION = 50
# Reuse the cosine and sine coefficients for every pose in a sweep.
with localcontext() as _ctx:
    _ctx.prec = _POSE_PRECISION
    _TRIG_TERMS = tuple((Decimal(1)/factorial(n), Decimal(1)/factorial(n+1))
                        for n in range(40, -1, -2))


def _turn(x, y, degrees):
    """Rotate one reference point in a coordinate plane with guard digits."""
    if not (x or y):
        return x, y
    remainder = degrees.remainder_near(90)
    for _ in range(int((degrees-remainder)/90) % 4):
        x, y = -y, x
    if not remainder:
        return x, y

    # After exact quarter turns, |angle| <= pi/4. Evaluate cos(angle)
    # and sin(angle)/angle in Horner form. The first omitted cosine
    # term is bounded by (pi/4)**42 / 42!, below the working precision.
    angle = remainder * _PI / 180
    z = -angle*angle
    cosine, sine = _TRIG_TERMS[0]
    for c, s in _TRIG_TERMS[1:]:
        cosine, sine = z.fma(cosine, c), z.fma(sine, s)
    sine *= angle
    return x*cosine - y*sine, y*cosine + x*sine


def _pose(origin, pivot, rotation, travel, index, intervals):
    # Compute pivot + R(origin - pivot) + delta before rounding to double.
    # Even cos(angle) can round to 1 while the radial motion is significant.
    with localcontext() as ctx:
        ctx.prec = _POSE_PRECISION

        def sample(total):
            # Rounding the fraction first can turn an exact revolution into
            # a small but significant motion at a distant pivot.
            return ctx.create_decimal_from_float(float(total)) * index / intervals

        angles = [sample(a).remainder_near(360) if a else 0 for a in rotation]
        position = [ctx.create_decimal_from_float(x) for x in origin]
        if any(angles):
            center = [ctx.create_decimal_from_float(float(p)) for p in pivot]
            offset = [x-p for x, p in zip(position, center)]
            for axis, degrees in enumerate(angles):
                if degrees:
                    i, j = (axis+1) % 3, (axis+2) % 3
                    offset[i], offset[j] = _turn(offset[i], offset[j], degrees)
            position = [p+x for p, x in zip(center, offset)]
        shift = [float(x+sample(d)) if d else float(x) for x, d in zip(position, travel)]
        return [float(a) for a in angles], shift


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
    local, origin = local_frame(source)
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["sample", "fraction", "moving", "fixed", "status", "overlap_volume"])
    peak = first_hit = None
    hits = 0
    for index in range(samples):
        t = index / (samples-1)
        if not index:
            solid = source
        else:
            angles, shift = _pose(origin, pivot, rotation, travel, index, samples-1)
            pose = local.rotate(angles) if any(angles) else local
            solid = pose.translate(shift)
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
