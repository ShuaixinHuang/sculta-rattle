"""Local coordinates for mesh placement and sampled assembly motion."""
# SPDX-License-Identifier: GPL-3.0-or-later
from decimal import Decimal, localcontext
from math import factorial

import numpy as np

from mesh_ops import measurement_origin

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


def reference_pose(origin, rotation, travel, *, scale=None, pivot=(0, 0, 0), index=1, intervals=1):
    """Return the XYZ rotation and final world position of one local origin."""
    # Compute pivot + R(scale * origin - pivot) + delta before rounding to double.
    # Even cos(angle) can round to 1 while the radial motion is significant.
    with localcontext() as ctx:
        ctx.prec = _POSE_PRECISION

        def sample(total):
            # Rounding the fraction first can turn an exact revolution into
            # a small but significant motion at a distant pivot.
            return ctx.create_decimal_from_float(float(total)) * index / intervals

        angles = [sample(a).remainder_near(360) if a else 0 for a in rotation]
        position = [ctx.create_decimal_from_float(float(x)) for x in origin]
        if scale is not None:
            # A decimal unit conversion such as 0.001 must cancel its
            # matching translation even at a very distant source origin.
            position = [x*Decimal(str(s)) for x, s in zip(position, scale)]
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


def local_frame(solid):
    """Center distant axes and return the solid and its local origin in world coordinates."""
    lo, hi = np.asarray(solid.bounding_box()).reshape(2, 3)
    origin = np.where(measurement_origin(lo, hi) != 0, (lo+hi)*.5, 0.)
    if origin.any():
        solid = solid.translate((-origin).tolist())
        # Manifold combines lazy transforms. Apply the shift before rotation.
        solid.status()
    return solid, origin


def transform_model(solid, rotation, translation, scale=None):
    """Scale and rotate the local shape, moving its reference point separately."""
    if scale == (1, 1, 1):
        scale = None
    if scale is not None or any(rotation):
        solid, origin = local_frame(solid)
        if origin.any():
            rotation, translation = reference_pose(origin, rotation, translation, scale=scale)
    if scale is not None:
        solid = solid.scale(scale)
    return solid.rotate(rotation).translate(translation)
