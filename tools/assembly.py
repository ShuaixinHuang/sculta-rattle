"""Static assembly placement, pair checks and exports in source units."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from itertools import combinations
from typing import Annotated, Literal

import manifold3d as md
import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from mesh_ops import measurement_origin, write_obj_mesh

Coord = Annotated[float, Field(allow_inf_nan=False, ge=-1e12, le=1e12)]
Vector = tuple[Coord, Coord, Coord]
Axis = Literal["x", "y", "z"]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$")]


class Instance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Identifier
    filename: str
    rotate_deg: Vector = (0, 0, 0)
    mate_to: Identifier | None = None
    placement: Literal["center", "+x", "-x", "+y", "-y", "+z", "-z"] = "center"
    offset: Vector = (0, 0, 0)


def local_frame(solid):
    """Center distant axes and return the solid and its local origin in world coordinates."""
    lo, hi = np.asarray(solid.bounding_box()).reshape(2, 3)
    origin = np.where(measurement_origin(lo, hi) != 0, (lo+hi)*.5, 0.)
    if origin.any():
        solid = solid.translate((-origin).tolist())
        # Manifold combines lazy transforms. Apply the shift before rotation.
        solid.status()
    return solid, origin


def _mate(solid, item, parent):
    # Mating removes the source position. Rotate locally to preserve the fit.
    solid, _ = local_frame(solid)
    solid = solid.rotate(item.rotate_deg)
    own = np.asarray(solid.bounding_box()).reshape(2, 3)
    # A world offset can also cancel the parent's large coordinates.
    shift = [math.fsum((p[0]/2, p[1]/2, d, -q[0]/2, -q[1]/2))
             for p, q, d in zip(parent.T, own.T, item.offset)]
    if item.placement != "center":
        dim = "xyz".index(item.placement[1])
        side = int(item.placement[0] == "+")
        shift[dim] = math.fsum((parent[side, dim], item.offset[dim], -own[1-side, dim]))
    return solid.translate(shift)


def place(parts, load):
    """Rotate around the origin, mate bounding boxes, then apply world offsets."""
    cache, placed = {}, {}
    count = 0
    for item in parts:
        if item.name in placed:
            raise ValueError("Each instance needs a unique name")
        if item.mate_to is None and item.placement != "center":
            raise ValueError("Face placement requires mate_to")
        if item.mate_to is not None and item.mate_to not in placed:
            raise ValueError("mate_to must name an earlier instance")
        if item.filename not in cache:
            cache[item.filename] = load(item.filename)
        solid = cache[item.filename]
        count += solid.num_tri()
        if count > 100000:
            raise ValueError("Reduce the assembly to 100000 triangles including repeated parts")
        if item.mate_to is None:
            moved = solid.rotate(item.rotate_deg).translate(item.offset)
        else:
            moved = _mate(solid, item, placed[item.mate_to]["bounds"])
        placed[item.name] = dict(solid=moved, bounds=np.asarray(moved.bounding_box()).reshape(2,3), item=item)
    return placed


def check_pair(a, first, b, second, tolerance):
    """Return the pair report and, for interference, the local geometry for diagnostics."""
    p, q = first["bounds"], second["bounds"]
    lo, hi = np.maximum(p[0], q[0]), np.minimum(p[1], q[1])
    row = dict(first=a, second=b, status="separate", overlap_volume=0.0)
    if np.any(lo-hi > tolerance):
        return row, None
    left, right = first["solid"], second["solid"]
    if np.all(lo < hi):
        # Large world coordinates can make the Boolean tolerance exceed
        # the penetration depth. Center on the possible overlap itself.
        origin = (lo + hi) * 0.5
        shift = (-origin).tolist()
        left, right = left.translate(shift), right.translate(shift)
        shared = left ^ right
        if shared.status() != md.Error.NoError:
            raise ValueError(f"Intersection failed for {a} and {b}")
        if not shared.is_empty():
            volume = shared.volume()
            if not math.isfinite(volume) or volume < 0:
                raise ValueError("Unexpected intersection volume")
            if volume > 0:
                row.update(status="interference", overlap_volume=volume)
                return row, (origin, left, right, shared)
    if left.min_gap(right, max(2*tolerance, 1e-7)) <= tolerance:
        row["status"] = "contact"
    return row, None


def check_pairs(placed, tolerance):
    return [check_pair(a, first, b, second, tolerance)[0]
            for (a, first), (b, second) in combinations(placed.items(), 2)]


def layout(placed, axis, gap):
    """Separate bounding intervals in their spatial order for illustration only."""
    i = "xyz".index(axis)
    shifts = {}
    end = None
    for name in sorted(placed, key=lambda n: placed[n]["bounds"][:, i].mean()):
        bounds = placed[name]["bounds"]
        shift = np.zeros(3)
        if end is not None:
            shift[i] = max(0.0, end + gap - bounds[0, i])
        end = bounds[1, i] + shift[i]
        shifts[name] = shift
    return shifts


def export_geometry(placed, shifts):
    obj = io.BytesIO()
    points, faces = [], []
    translations = {}
    step = 0
    for name, part in placed.items():
        mesh = part["solid"].to_mesh64()
        # Each input is one rigid mesh. Report its full translation from
        # the source coordinates, including any shift before rotation.
        translations[name] = mesh.get_run_transform(0)[:, 3].tolist()
        xyz = np.asarray(mesh.vert_properties[:, :3])
        triangles = np.asarray(mesh.tri_verts, dtype=np.int64)+step
        obj.write(f"o {name}\n".encode())
        write_obj_mesh(obj, xyz, triangles)
        points.append(xyz+shifts[name])
        faces.append(triangles)
        step += len(xyz)
    return obj.getvalue(), np.vstack(points), np.vstack(faces), translations


def bill(parts):
    groups = {}
    for part in parts:
        groups.setdefault(part.filename, []).append(part.name)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["source", "quantity", "instances"])
    for filename, names in groups.items():
        cell = filename if filename.lstrip()[:1] not in ("=", "+", "-", "@") else "'"+filename
        writer.writerow([cell, len(names), " ".join(names)])
    return stream.getvalue().encode("utf-8-sig")
