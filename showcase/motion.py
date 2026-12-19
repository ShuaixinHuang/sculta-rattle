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

    if model == 3 and shot == 1:
        from choreography import snap
        from models import rigs
        snap(rigs[3],u,turn)
        return out
    if model >= 3:
        from models import rigs
        from gear import articulate
        articulate(out, rigs[model], model, u, turn)
    elif model == 2:
        radius = np.hypot(x,z-4.6)
        turn(radius > 3.2, [0,0,0], (0,2), 2*pi*u)
        turn((radius > 1.35) & (radius < 3.2), [0,0,0], (0,2), -pi*(u+beat*.32))
        turn((radius < 1.3) & (radius > .5), [0,0,0], (0,2), 4*pi*u)
    elif model == 1:
        for side in [-1,1]:
            barrels = (y < -1.55) & (side*x > .9) & (z > 5)
            recoil = (u*4 + (.5 if side==1 else 0)) % 1
            out[barrels,:,1] += .76*sin(pi*recoil)**2
        turn(z > 5, [0,0,1], (0,1), .68*sin(2*pi*u-.8))
    else:
        beat = 1 - abs(cos(pi*u))**5
        for side in (-1,1):
            lateral = side*x
            wings = (y > .84) & (lateral > 1.1)
            turn(wings, [side*1.16,1.1,1.5], (0,2), -side*.68*beat)
            arm = (lateral > 1.58) & (y < .65) & (z > 2.9)
            turn(arm & (z < 5.25), [side*2.2,-.12,.62], (1,2), -.86*beat)
            turn(arm, [side*1.78,0,1.7], (0,2), side*(1.12*beat+.25*sin(4*pi*u)))
    return out
