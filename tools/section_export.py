"""Measure planar mesh sections and export them in the input coordinate system."""
# SPDX-License-Identifier: GPL-3.0-or-later
from io import StringIO
import math

import manifold3d as md
import numpy as np

from mesh_ops import measurement_origin


def _separate(parts, axis):
    """Split only at empty gaps. Nested or touching shells stay together."""
    group = []
    end = -math.inf
    for box, part in sorted(parts, key=lambda pair: pair[0][axis]):
        if group and box[axis] > end:
            yield group
            group = []
        group.append((box, part))
        end = max(end, box[axis+3])
    if group:
        yield group


def _slice_groups(active):
    # A body in another row may span an entire column gap. Recheck both
    # axes in each smaller group, without recursing on the Python stack.
    pending = [active] if active else []
    while pending:
        group = pending.pop()
        if len(group) == 1:
            yield group
            continue
        for axis in (0, 1):
            split = list(_separate(group, axis))
            if len(split) > 1:
                pending.extend(reversed(split))
                break
        else:
            yield group


def _group_solid(group):
    if len(group) == 1:
        return group[0][1]
    # At large coordinates decompose() can return an internal shell on its
    # own. Keep the original winding so the slicer subtracts its cavity.
    points, faces = [], []
    start = 0
    for _, part in group:
        mesh = part.to_mesh64()
        points.append(mesh.vert_properties[:, :3])
        faces.append(mesh.tri_verts + start)
        start += len(points[-1])
    solid = md.Manifold(md.Mesh64(np.vstack(points), np.vstack(faces)))
    if solid.status() != md.Error.NoError:
        raise ValueError("Could not reconstruct the section solids")
    return solid


def _thin_section(piece, height, span):
    # Even an isolated bar can be thinner than the slice tolerance set by
    # its length. Match in-plane exponents using powers of two, then restore
    # the coordinates before measuring lengths in the original units.
    powers = np.frexp(span)[1]
    scale = np.ldexp(np.ones(2), np.maximum(powers.min() - powers, np.finfo(float).minexp))
    section = piece.scale((*scale, 1.)).slice(height)
    if section.is_empty():
        raise ValueError("A solid crossing the plane lost its section at this precision")
    return [p / scale for p in section.to_polygons()], section.area() / scale.prod()


def slice_mesh(solid, offset, heights, faces):
    """Slice a locally centered mesh, retrying separate groups if vertices are missing."""
    initial = solid.slice(offset)
    # Each triangle straddling the plane contributes one contour segment.
    # Coincident endpoints can reduce the count, so a mismatch triggers
    # a closer look rather than failing valid cuts through mesh vertices.
    a, b, c = (heights > offset)[faces].T
    if initial.num_vert() == np.count_nonzero((a != b) | (b != c)):
        return initial.to_polygons(), (0., 0.), initial.area()

    components = solid.decompose()
    active = []
    for part in components:
        box = part.bounding_box()
        if box[2] <= offset < box[5]:
            active.append((box, part))
    loops, origins, areas = [], [], []
    for group in _slice_groups(active):
        whole = len(group) == len(components)
        piece = solid if whole else _group_solid(group)
        lo, hi = np.asarray(piece.bounding_box()).reshape(2, 3)
        origin = np.zeros(3) if whole else measurement_origin(lo, hi)
        if origin.any():
            piece = piece.translate((-origin).tolist())
        height = offset - origin[2]
        section = initial if whole else piece.slice(height)
        if section.is_empty() and lo[2] < offset:
            contours, area = _thin_section(piece, height, hi[:2] - lo[:2])
        else:
            contours, area = section.to_polygons(), section.area()
        loops.extend(np.asarray(loop, dtype=np.float64) for loop in contours)
        origins.extend([origin[:2]] * len(contours))
        areas.append(area)
    return loops, origins, math.fsum(areas)


def _corner_areas(loop, *, ignore_roundoff=False):
    """Signed area of each vertex and its two neighbors."""
    dx, dy = (np.roll(loop, -1, axis=0) - loop).T
    turn = np.roll(dx, 1)*dy - np.roll(dy, 1)*dx
    if ignore_roundoff:
        # Bound the effect of a few local coordinate steps on the cross
        # product. World coordinates would hide small but distinct corners.
        ux, uy = np.spacing(np.max(np.abs(loop), axis=0))
        error = uy*np.abs(dx) + ux*np.abs(dy)
        turn[np.abs(turn) <= 4*(error + np.roll(error, 1))] = 0
    return turn / 2


def _signed_area(loop):
    # Use one corner as the origin to avoid cancellation far from zero.
    x, y = (loop - loop[0]).T
    return np.sum(x[:-1]*y[1:] - x[1:]*y[:-1]) / 2


def _drawing_loops(loops, origins):
    for loop, origin in zip(loops, origins):
        if not np.any(origin):
            yield loop
            continue
        # Check each contour separately so a small hole can't hide in
        # the net area of a much larger outer boundary.
        area = _signed_area(loop)
        limit = 1e-3*abs(area)
        drawing = loop + origin
        if not np.array_equal(drawing - origin, loop):
            # A slice through a triangulated face inserts intermediate points
            # that can round onto a corner or kink an otherwise straight edge.
            corners = loop[_corner_areas(loop, ignore_roundoff=True) != 0]
            drawing = corners + origin
            if len(drawing) < 3 or np.any(np.all(drawing == np.roll(drawing, 1, axis=0), axis=1)):
                raise ValueError("Section corners merge at this coordinate precision. "
                                 "Move the model closer to the origin.")
            # Opposite changes at corners can cancel in the total area.
            # Allow sign changes due only to noise on nearly straight edges.
            before, after = _corner_areas(corners), _corner_areas(drawing)
            if np.any((np.sign(before) != np.sign(after)) & (np.abs(before-after) > limit)):
                raise ValueError("Section corners flatten or reverse at this coordinate precision. "
                                 "Move the model closer to the origin.")
        if not area or abs(_signed_area(drawing) - area) > limit:
            raise ValueError("Section contour area changes by over 0.1% at this coordinate precision. "
                             "Move the model closer to the origin.")
        yield drawing


def section_bytes(loops, fmt, origin=(0., 0.)):
    """Return source-unit dimensions, total contour length and vector bytes."""
    origins = np.broadcast_to(origin, (len(loops), 2))
    lows = np.array([p.min(axis=0) for p in loops])
    highs = np.array([p.max(axis=0) for p in loops])
    # Subtract a common origin before taking the span, even if several
    # contours share the same large offset along just one drawing axis.
    delta = origins - origins.min(axis=0)
    width, height = (highs + delta).max(axis=0) - (lows + delta).min(axis=0)
    if min(width, height) <= 0:
        raise ValueError("Section has zero extent")
    length = math.fsum(np.linalg.norm(p-np.roll(p, 1, axis=0), axis=1).sum() for p in loops)
    # Restore drawing coordinates only after measuring the local contours.
    if np.any(origins):
        loops = _drawing_loops(loops, origins)
    out = StringIO()
    if fmt == "svg":
        lo = (lows + origins).min(axis=0)
        hi = (highs + origins).max(axis=0)
        # Flip only display Y. Keep path data in the same coordinates as DXF.
        out.write(f'<svg xmlns="http://www.w3.org/2000/svg" '
                  f'viewBox="{lo[0]} {-hi[1]} {width} {height}">')
        out.write('<path fill="#126659" fill-rule="evenodd" transform="scale(1,-1)" d="')
        for loop in loops:
            out.write("M")
            for x, y in loop:
                out.write(f"{float(x)} {float(y)} ")
            out.write("Z ")
        out.write('"/></svg>')
    else:
        # ASCII R12, closed 2D polylines. Coordinates have no implicit unit conversion.
        def pair(code, value):
            out.write(f"{code}\n{value}\n")

        pair(0, "SECTION")
        pair(2, "HEADER")
        pair(9, "$ACADVER")
        pair(1, "AC1009")
        pair(0, "ENDSEC")
        pair(0, "SECTION")
        pair(2, "ENTITIES")
        for loop in loops:
            pair(0, "POLYLINE")
            pair(8, 0)
            pair(66, 1)
            pair(70, 1)
            pair(10, 0)
            pair(20, 0)
            pair(30, 0)
            for x, y in loop:
                pair(0, "VERTEX")
                pair(8, 0)
                pair(10, float(x))
                pair(20, float(y))
                pair(30, 0)
            pair(0, "SEQEND")
            pair(8, 0)
        pair(0, "ENDSEC")
        pair(0, "EOF")
    return [float(width), float(height)], float(length), out.getvalue().encode("ascii")
