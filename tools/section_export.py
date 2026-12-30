"""Serialize planar mesh sections in the input coordinate system."""
# SPDX-License-Identifier: GPL-3.0-or-later
from io import StringIO

import numpy as np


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


def _drawing_loops(loops, origin):
    for loop in loops:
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
    lo = np.min([p.min(axis=0) for p in loops], axis=0)
    hi = np.max([p.max(axis=0) for p in loops], axis=0)
    width, height = hi-lo
    if min(width, height) <= 0:
        raise ValueError("Section has zero extent")
    length = sum(np.linalg.norm(p-np.roll(p, 1, axis=0), axis=1).sum() for p in loops)
    # Restore drawing coordinates only after measuring the local contours.
    if np.any(origin):
        lo += origin
        hi += origin
        loops = _drawing_loops(loops, origin)
    out = StringIO()
    if fmt == "svg":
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
