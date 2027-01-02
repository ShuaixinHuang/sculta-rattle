"""Parametric mechanical reference geometry, in caller-selected units."""
# SPDX-License-Identifier: GPL-3.0-or-later
import math
from pathlib import Path
from typing import Annotated, Literal

import manifold3d as md
import numpy as np
from pydantic import Field

Dim = Annotated[float, Field(gt=0.0001, le=100000, allow_inf_nan=False)]
Bore = Annotated[float, Field(ge=0, le=100000, allow_inf_nan=False)]
Fmt = Literal["obj", "stl"]
Teeth = Annotated[int, Field(ge=18, le=120)]
_CYLINDER_SEGMENTS = 96
_BOLT_HOLE_SEGMENTS = 48


def planetary_layout(sun_teeth, planet_teeth, planets, module):
    ring = sun_teeth+2*planet_teeth
    orbit = (sun_teeth+planet_teeth)*module/2
    if (ring+sun_teeth)%planets:
        raise ValueError("Sun plus ring tooth count must be divisible by planet count")
    if 2*orbit*math.sin(math.pi/planets) <= (planet_teeth+2)*module:
        raise ValueError("Planet tip circles overlap")
    if ring > 180 or sun_teeth+ring+planets*planet_teeth > 640:
        raise ValueError("Reduce tooth count or planet count for the assembly budget")
    return ring, orbit


def gear_outline(teeth, module, internal_space=False, *, bore=0):
    """Sample both involute flanks. Root transitions are radial, without fillets."""
    pressure = math.radians(20)
    pitch = teeth*module/2
    base = pitch*math.cos(pressure)
    root = pitch - module*(0.9 if internal_space else 1.25)
    tip = pitch + module*(1.25 if internal_space else 1)
    half = (math.pi/2 + (0.065 if internal_space else -0.035))/teeth
    angles = np.linspace(math.acos(base/max(root, base)), math.acos(base/tip), 13)
    radii = base/np.cos(angles)
    widths = half + math.tan(pressure)-pressure - (np.tan(angles)-angles)
    if widths[-1] <= 0:
        raise ValueError("Invalid gear tip")
    if root < base:
        radii = np.r_[root, radii]
        widths = np.r_[widths[0], widths]
    step = math.tau/teeth
    # Each root chord passes closer to the axis than the nominal root
    # circle. Refine only when the bore can reach a chord. Limit the
    # extra vertices per tooth to keep planetary assemblies within budget.
    gap = step - 2*widths[0]
    segments = 2
    while segments < 8 and bore >= 2*root*math.cos(gap/(2*segments)):
        segments *= 2
    roots = [step/2] if segments == 2 else np.linspace(widths[0], step-widths[0], segments+1)[1:-1]
    theta = np.r_[-widths, 0, widths[::-1], roots]
    radius = np.r_[radii, tip, radii[::-1], np.full(segments-1, root)]
    phase = theta[None,:] + step*np.arange(teeth)[:,None]
    return np.stack((radius*np.cos(phase), radius*np.sin(phase)), axis=-1).reshape(-1,2)


def helix(mean_diameter, wire, pitch, turns):
    """Sweep a radial/vertical circular section and cap both ends."""
    if mean_diameter <= wire or pitch <= wire:
        raise ValueError("Mean diameter and pitch must both exceed wire diameter")
    steps, sides = 64*turns, 16
    t = np.linspace(0, turns*math.tau, steps+1)[:,None]
    a = math.tau*np.arange(sides)/sides
    radius = (mean_diameter + wire*np.cos(a))/2
    points = np.empty((steps+1, sides, 3))
    points[:, :, 0] = radius*np.cos(t)
    points[:, :, 1] = radius*np.sin(t)
    points[:, :, 2] = (t/math.tau-turns/2)*pitch + wire*np.sin(a)/2

    # Each vertex before the last ring starts one pair of side triangles.
    # Reserve the remaining pairs for the two end caps.
    end = steps*sides
    faces = np.empty((end+sides-2, 2, 3), dtype=np.uint64)
    for i in range(2):
        for k in range(sides):
            u = i*sides+k
            v = i*sides+(k+1)%sides
            # Mirror the diagonals on the upper and lower halves so both
            # interpolate the pitch over the same XY triangles. Alternate
            # between steps to keep the sweep symmetric about the X axis.
            if (k < sides//2) == (i % 2 == 0):
                faces[u] = (u, u+sides, v+sides), (u, v+sides, v)
            else:
                faces[u] = (u, u+sides, v), (u+sides, v+sides, v)

    # Repeat the two-step pattern in place, shifting only vertex indices.
    blocks = faces[:end].reshape(steps//2, 4*sides, 3)
    offsets = np.arange(2*sides, end, 2*sides, dtype=np.uint64)
    np.add(blocks[0], offsets[:, None, None], out=blocks[1:])
    for k in range(1, sides-1):
        faces[end+k-1] = (0, k, k+1), (end, end+k+1, end+k)
    return md.Manifold(md.Mesh64(points.reshape(-1, 3), faces.reshape(-1, 3)))


def _sleeve_mesh(outer, length, bore_a, bore_b, sides=_CYLINDER_SEGMENTS):
    """Join coaxial rings along a closed (diameter, Z) profile."""
    if max(bore_a, bore_b) >= outer:
        raise ValueError("Bores must be smaller than the outer diameter")
    # A Boolean tolerance based on the whole sleeve can erase a thin wall
    # or a small shoulder. Give each requested ring its own vertices.
    half = length/2
    profile = [(outer, -half), (outer, half), (bore_b, half)]
    if bore_a != bore_b:
        profile.extend([(bore_b, 0), (bore_a, 0)])
    profile.append((bore_a, -half))

    angles = np.arange(sides)*math.tau/sides
    circle = np.column_stack((np.cos(angles), np.sin(angles)))/2
    points = np.vstack([np.column_stack((diameter*circle, np.full(sides, z)))
                        for diameter, z in profile])
    # Walk around each ring, then along the profile. Both seams wrap
    # to the same vertex indices so the two end faces close the sleeve.
    a = np.arange(len(points), dtype=np.uint64).reshape(-1, sides)
    b = np.roll(a, -1, axis=1)
    c = np.roll(a, -1, axis=0)
    d = np.roll(b, -1, axis=0)
    faces = np.stack((a, b, d, a, d, c), axis=-1).reshape(-1, 3)
    return points, faces


def coupling(outer, length, bore_a, bore_b):
    return md.Manifold(md.Mesh64(*_sleeve_mesh(outer, length, bore_a, bore_b)))


def _washer(outer, diameter, length, fmt):
    points, faces = _sleeve_mesh(outer, length, diameter, diameter)
    sides = _CYLINDER_SEGMENTS
    wall = (outer-diameter)/2
    # The first and last rings share the bottom face. Both end faces use
    # the same XY coordinates. Project each gap onto its radial direction
    # before measuring it to avoid subtracting two rounded radii.
    radial = points[:sides, :2] / (outer/2)
    # A regular polygon's wall narrows by this much at each facet midpoint.
    limit = wall * (1-math.cos(math.pi/sides))

    def wall_preserved(xy):
        gap = np.einsum("ij,ij->i", xy[:sides]-xy[-sides:], radial)
        return np.all(np.abs(gap-wall) <= limit)

    xy = points[:, :2]
    if not wall_preserved(xy):
        raise ValueError("Washer wall too thin for mesh precision. Increase the wall thickness.")
    if fmt == "stl" and not wall_preserved(xy.astype(np.float32).astype(np.float64)):
        raise ValueError("STL rounding distorts the washer wall. Use OBJ or increase the wall thickness.")
    return md.Manifold(md.Mesh64(points, faces))


def _bearing(outer, bore, width, balls):
    if outer <= bore:
        raise ValueError("Outer diameter must exceed bore")
    mid = (outer+bore)/4
    gap = (outer-bore)/4
    radius = min(gap*.46, width*.44, mid*math.sin(math.pi/balls)*.9)

    # The outer ring's bore reaches inward at each facet midpoint. Bound
    # that displacement at the bore radius, and allow both surfaces to
    # round to float32 so OBJ and STL use the same ring resolution.
    opening = 2*mid+gap
    clearance = gap/2 - radius - outer*float(np.finfo(np.float32).eps)
    for sides in (_CYLINDER_SEGMENTS, 2*_CYLINDER_SEGMENTS):
        if opening/2 * (1-math.cos(math.pi/sides)) < clearance:
            break
    else:
        raise ValueError("Radial gap too narrow for faceted rings. Increase the outer diameter "
                         "or reduce the bore.")

    inner_v, inner_f = _sleeve_mesh(2*mid-gap, width, bore, bore)
    outer_v, outer_f = _sleeve_mesh(outer, width, opening, opening, sides)
    # The inner ring fits inside its nominal radius and neighboring balls
    # clear each other by construction. Keep all shells independently indexed.
    ball = md.Manifold.sphere(radius, 24).to_mesh64()
    angles = np.arange(balls)*math.tau/balls
    centers = np.column_stack((mid*np.cos(angles), mid*np.sin(angles), np.zeros(balls)))
    ball_v = centers[:, None, :] + ball.vert_properties[:, :3]
    first = len(inner_v) + len(outer_v)
    offsets = first + np.arange(balls, dtype=np.uint64)*len(ball.vert_properties)
    ball_f = ball.tri_verts + offsets[:, None, None]
    points = np.vstack((inner_v, outer_v, ball_v.reshape(-1, 3)))
    faces = np.vstack((inner_f, outer_f + len(inner_v), ball_f.reshape(-1, 3)))
    return md.Manifold(md.Mesh64(points, faces)), 2*radius


def _hex_fastener(kind, outer, diameter, length, fmt):
    """Build a nut face or bolt underside between concentric polygons."""
    h = outer/2
    x = h/math.sqrt(3)
    corners = [(2*x, 0), (x, h), (-x, h), (-2*x, 0), (-x, -h), (x, -h)]
    sides = _CYLINDER_SEGMENTS
    angles = np.arange(sides)*math.tau/sides
    ring = np.column_stack((np.cos(angles), np.sin(angles))) * (diameter/2)
    xy = np.vstack((ring, corners))

    # Join each flat to its nearest ring vertex and fan each half arc
    # to the nearer corner. A Boolean can erase the gap at all six flats.
    step = sides//6
    cap = []
    for i in range(6):
        left, right = sides+i, sides+(i+1)%6
        middle = i*step + step//2
        cap.append((left, right, middle))
        for k in range(i*step, (i+1)*step):
            cap.append(((k+1)%sides, k, left if k < middle else right))
    cap = np.asarray(cap, dtype=np.uint64)

    # A rounded ring can touch a flat between its two corners without
    # merging any vertices. Each cap triangle must still face +Z.
    def cap_faces_up(points):
        a, b, c = points[cap].transpose(1, 0, 2)
        dx, dy = (b-a).T
        u, v = (c-a).T
        return np.all(dx*v > dy*u)

    feature = "Nut bore" if kind == "nut" else "Bolt shank"
    if not cap_faces_up(xy):
        raise ValueError(f"{feature} reaches a flat at mesh precision. Increase the clearance.")
    if fmt == "stl" and not cap_faces_up(xy.astype(np.float32).astype(np.float64)):
        raise ValueError(f"{feature} reaches a flat at STL precision. Use OBJ or increase the clearance.")

    # Each cap triangle starts with one boundary edge. The inside edges
    # run clockwise, so extruding them down makes an outward-facing shank.
    n = len(xy)
    a, b, _ = cap.T
    walls = np.column_stack((a, b, b+n, a, b+n, a+n)).reshape(-1, 3)
    if kind == "nut":
        z = np.repeat((-length/2, length/2), n)
        faces = np.vstack((cap+n, cap[:, ::-1], walls))
    else:
        def disk(first, count):
            i = np.arange(first+1, first+count-1, dtype=np.uint64)
            return np.column_stack((np.full_like(i, first), i, i+1))

        # Both walls share the underside at Z=0. Close only the two far ends.
        z = np.zeros(2*n)
        z[n:n+sides] = -length
        z[n+sides:] = .65*diameter
        faces = np.vstack((cap[:, ::-1], walls, disk(n, sides)[:, ::-1], disk(n+sides, 6)))
    points = np.column_stack((np.vstack((xy, xy)), z))
    return md.Manifold(md.Mesh64(points, faces))


def _check_flange_holes(part, thickness, bore, centers, hole_diameter, fmt):
    """Check the cut and both ends of each hole before writing the mesh."""
    from scipy.spatial import cKDTree

    if len(part.decompose()) != 1 or part.genus() != len(centers) + int(bore > 0):
        raise ValueError("Flange must retain one body with separate through holes. "
                         "Check hole diameters and clearances.")

    # A solid can keep its topology while losing corners of a small cut.
    # Match the intended polygon on each face, allowing extra split edges.
    xyz = part.to_mesh64().vert_properties[:, :3]
    caps = [cKDTree(xyz[np.isclose(xyz[:, 2], z, rtol=md.MIN_RELATIVE_PRECISION, atol=0), :2])
            for z in (-thickness/2, thickness/2)]
    rings = [("bolt hole", centers, hole_diameter, _BOLT_HOLE_SEGMENTS)]
    if bore:
        rings.append(("center bore", [(0, 0, 0)], bore, _CYLINDER_SEGMENTS))
    for label, origins, diameter, sides in rings:
        angles = np.arange(sides)*math.tau/sides
        ring = np.column_stack((np.cos(angles), np.sin(angles))) * (diameter/2)
        expected = np.asarray(origins)[:, None, :2] + ring
        # Limit corner displacement to the sagitta of one original facet.
        limit = diameter * math.sin(math.pi/(2*sides))**2
        for cap in caps:
            distance, index = cap.query(expected)
            if np.any(distance > limit):
                raise ValueError(f"Flange {label} loses detail at mesh precision. "
                                 "Increase its diameter or clearance.")
            if fmt == "stl":
                rounded = cap.data[index].astype(np.float32).astype(np.float64)
                if np.any(np.linalg.norm(rounded - expected, axis=-1) > limit):
                    raise ValueError(f"Flange {label} loses detail at STL precision. "
                                     "Use OBJ or increase its diameter.")


def register(server, primitive, export):
    def cylinder(diameter, height, segments=_CYLINDER_SEGMENTS):
        return primitive("cylinder", (diameter/2, height), segments)

    def drill(blank, bore, height):
        return blank - cylinder(bore, 2*height) if bore else blank

    def profile(teeth, module, width, space=False, *, bore=0):
        ring = gear_outline(teeth,module,space,bore=bore)
        return md.CrossSection.even_odd([ring]).extrude(width).translate((0,0,-width/2))

    def spur(teeth, module, width, bore):
        if bore >= (teeth-2.5)*module:
            raise ValueError("Bore reaches the tooth roots")
        part = drill(profile(teeth,module,width,bore=bore),bore,width)
        # Closed fragments can pass a volume check. The actual faceted
        # cut must leave a single gear with one through hole.
        if bore and (len(part.decompose()) != 1 or part.genus() != 1):
            raise ValueError("Bore must leave one connected gear with a through hole. "
                             "Check the bore diameter and tooth root clearance.")
        return part

    @server.tool()
    def sculta_gear(teeth: Teeth, module: Dim, width: Dim, bore: Bore = 0,
                    format: Fmt = "obj") -> dict[str, object]:
        """20-degree involute spur gear. Bore is a diameter. Simplified roots and backlash."""
        return export("gear", format, spur(teeth,module,width,bore),
                      pitch_diameter=teeth*module, outside_diameter=(teeth+2)*module)

    @server.tool()
    def sculta_fastener(kind: Literal["bolt","nut","washer"], diameter: Dim,
                        length: Dim, outer: Dim, format: Fmt = "obj") -> dict[str, object]:
        """Unthreaded fit model. diameter = shank or through-hole diameter.
        outer = hex width across flats or washer OD. length = shank length or thickness.
        Bolt head height is 0.65 times shank diameter and underside sits at Z=0.
        Use OBJ for thin washer walls or small clearances between the shank or bore and the flats."""
        if outer <= diameter:
            raise ValueError("Outer dimension must exceed shaft or hole diameter")
        if kind == "washer":
            part = _washer(outer, diameter, length, format)
        else:
            part = _hex_fastener(kind, outer, diameter, length, format)
        return export(kind,format,part,threaded=False)

    @server.tool()
    def sculta_flange(outer: Dim, bore: Bore, thickness: Dim, bolt_circle: Dim,
                      hole_diameter: Dim, holes: Annotated[int, Field(ge=2, le=48)],
                      format: Fmt = "obj") -> dict[str, object]:
        """Circular flange. All transverse dimensions are diameters. First hole on +X.
        Use OBJ if STL rounding distorts the bolt holes."""
        if (bolt_circle + hole_diameter >= outer*math.cos(math.pi/_CYLINDER_SEGMENTS) or
                bolt_circle - hole_diameter <= bore or
                bolt_circle*math.sin(math.pi/holes) <= hole_diameter):
            raise ValueError("Holes must clear each other, the bore and the outer rim")
        blank = drill(cylinder(outer,thickness),bore,thickness)
        cutter = cylinder(hole_diameter,2*thickness,_BOLT_HOLE_SEGMENTS)
        centers = [(bolt_circle/2*math.cos(i*math.tau/holes),
                    bolt_circle/2*math.sin(i*math.tau/holes),0) for i in range(holes)]
        tools = [cutter.translate(p) for p in centers]
        part = blank - md.Manifold.batch_boolean(tools,md.OpType.Add)
        _check_flange_holes(part, thickness, bore, centers, hole_diameter, format)
        return export("flange",format,part,hole_centers=centers)

    @server.tool()
    def sculta_coupling(outer: Dim, length: Dim, bore_a: Dim, bore_b: Dim,
                        format: Fmt = "obj") -> dict[str, object]:
        """Rigid sleeve with coaxial bores meeting halfway. A faces -Z and B faces +Z."""
        return export("coupling", format, coupling(outer, length, bore_a, bore_b))

    @server.tool()
    def sculta_spring(mean_diameter: Dim, wire: Dim, pitch: Dim,
                      turns: Annotated[int, Field(ge=1, le=40)],
                      format: Fmt = "obj") -> dict[str, object]:
        """Open-coil helix with planar end caps. Pitch is axial advance per turn."""
        return export("spring",format,helix(mean_diameter,wire,pitch,turns),
                      axial_span=turns*pitch+wire)

    @server.tool()
    def sculta_bearing(outer: Dim, bore: Dim, width: Dim,
                       balls: Annotated[int, Field(ge=3, le=48)] = 8,
                       format: Fmt = "obj") -> dict[str, object]:
        """Schematic ball bearing with two straight rings and separate balls, no cage or raceway."""
        part, diameter = _bearing(outer, bore, width, balls)
        return export("bearing", format, part, ball_count=balls, ball_diameter=diameter)

    @server.tool()
    def sculta_planetary(module: Dim, width: Dim, sun_teeth: Teeth = 24,
                         planet_teeth: Teeth = 18,
                         planets: Annotated[int, Field(ge=2, le=6)] = 3,
                         sun_bore: Bore = 0, planet_bore: Bore = 0,
                         format: Fmt = "obj") -> dict[str, object]:
        """Static planetary layout with three reusable models and sculta_assemble inputs.
        No carrier or shafts. The nominal speed ratio assumes fixed ring and sun input."""
        ring, orbit = planetary_layout(sun_teeth, planet_teeth, planets, module)
        solids = {
            "sun": spur(sun_teeth,module,width,sun_bore),
            "planet": spur(planet_teeth,module,width,planet_bore),
            "ring": cylinder((ring+7)*module,width)-profile(ring,module,2*width,True),
        }
        models = {}
        try:
            for role, solid in solids.items():
                models[role] = export(role,format,solid)
        except Exception:
            for saved in models.values():
                Path(saved["path"]).unlink(missing_ok=True)
            raise
        def instance(name, role, angle=0, x=0, y=0):
            return dict(name=name,filename=Path(models[role]["path"]).name,
                        rotate_deg=[0,0,angle%360],offset=[x,y,0])
        # Align the first planet gap with the sun tooth on +X, then phase
        # the ring's internal spaces and the other planets at their mesh points.
        parts = [instance("sun","sun"),instance("ring","ring",(1-planet_teeth)*180/ring)]
        for i in range(planets):
            a = i*360/planets
            phase = a+180+(180+sun_teeth*a)/planet_teeth
            parts.append(instance(f"planet_{i+1}","planet",phase,
                                  orbit*math.cos(math.radians(a)),orbit*math.sin(math.radians(a))))
        return dict(models=models, parts=parts, ring_teeth=ring, orbit_radius=orbit,
                    nominal_ratio=1+ring/sun_teeth)
