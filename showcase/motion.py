"""Pose rigid subassemblies about their mechanical pivots (Z up, front -Y)."""
from math import sin, cos, pi
import numpy as np

def pose(vertices, model, shot, u):
    out = vertices.copy()
    x, y, z = vertices.mean(axis=1).T
    z = z + 4.6
    beat = sin(pi * u)**2

    def turn(mask, pivot, axis, angle):
        a, b = axis
        relative = out[mask] - pivot
        p, q = relative[..., a].copy(), relative[..., b].copy()
        relative[..., a] = p*cos(angle) - q*sin(angle)
        relative[..., b] = p*sin(angle) + q*cos(angle)
        out[mask] = relative + pivot

    if model == 2:
        ring = y > 1.60
        turn(ring, [0, 1.62, 1.4], (0, 2), pi*u*(1 if shot==3 else -1))
    for side in (-1, 1):
        lateral = side*x
        if model == 0:
            wings = (lateral > 0) & (y > .84) & (lateral > 1.1)
            turn(wings, [side*1.16, 1.1, 1.5], (0, 2), -side*.56*beat)
        arm = (lateral > 1.58) & (y < .65) & (z > 2.9)
        lower = arm & (z < 5.25)
        elbow = [side*2.2, -.12, .62]
        shoulder = [side*1.78, 0, 1.7]
        if model == 0:
            turn(lower, elbow, (1, 2), -.58*beat)
            turn(arm, shoulder, (0, 2), side*1.07*beat)
        elif model == 1:
            guard = sin(pi*min(1, max(0,(u-.045*side)*1.1)))**2
            turn(lower, elbow, (1, 2), -1.65*guard)
            turn(arm, shoulder, (1, 2), -.64*guard)
            turn(arm, shoulder, (0, 1), -side*.47*guard)
        else:
            active = side == (1 if shot==3 else -1)
            turn(lower, elbow, (1, 2), -.32*beat if active else -.91*beat)
            turn(arm, shoulder, (1, 2), -1.35*beat if active else .25*beat)
    return out
