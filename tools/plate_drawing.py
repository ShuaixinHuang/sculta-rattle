"""Dimensioned rectangular plate drawings in millimeters."""
# SPDX-License-Identifier: GPL-3.0-or-later
import csv
import io
import math
from pathlib import Path
from typing import Annotated, Literal

from matplotlib.figure import Figure
from matplotlib.patches import Circle, Rectangle
from pydantic import BaseModel, ConfigDict, Field

Length = Annotated[float, Field(gt=0, le=10000, allow_inf_nan=False)]


class Hole(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Length
    y: Length
    diameter: Length
    depth: Length | None = None
    recess: Literal["counterbore", "countersink"] | None = None
    outer: Length | None = None
    recess_depth: Length | None = None
    thread_pitch: Length | None = None

    def size(self):
        d = self.outer or self.diameter
        return d, d

    def kind(self):
        if self.thread_pitch:
            return "THREAD"
        if self.recess:
            return "CBORE" if self.recess == "counterbore" else "CSINK"
        return "BLIND" if self.depth else "THRU"

    def callout(self):
        spec = "D"+number(self.diameter)
        if self.thread_pitch:
            spec = "M"+number(self.diameter)+" x "+number(self.thread_pitch)
        spec += " / "+("Z"+number(self.depth) if self.depth else "THRU")
        if self.recess:
            spec += f"   {self.kind()} D{number(self.outer)} Z{number(self.recess_depth)}"
        return spec

    def volume(self, thickness):
        r = self.diameter/2
        result = math.pi*r*r*(self.depth or thickness)
        if self.recess:
            R = self.outer/2
            extra = R*R-r*r if self.recess == "counterbore" else (R-r)*(R+2*r)/3
            result += math.pi*extra*self.recess_depth
        return result


class Pocket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Length
    y: Length
    width: Length
    height: Length
    depth: Length
    radius: Annotated[float, Field(ge=0, le=5000, allow_inf_nan=False)] = 0.

    def size(self):
        return self.width, self.height

    def kind(self):
        return "SLOT" if 2*self.radius == min(self.size()) and self.width != self.height else "POCKET"

    def boundary(self, steps=32):
        """Emit local XY and DXF bulge. One step gives exact quarter arcs."""
        r = self.radius
        a,b = self.width/2-r,self.height/2-r
        if not r:
            return [(-a,-b,0),(a,-b,0),(a,b,0),(-a,b,0)]
        points = []
        for i,(cx,cy) in enumerate(((a,-b),(a,b),(-a,b),(-a,-b))):
            for j in range(steps+1):
                # Adjacent arcs share an endpoint when a straight side disappears.
                if j == steps and (b if i%2==0 else a) == 0:
                    continue
                angle = (i-1+j/steps)*math.pi/2
                points.append((cx+r*math.cos(angle),cy+r*math.sin(angle),
                               math.tan(math.pi/(8*steps)) if j<steps else 0.))
        return points

    def callout(self):
        radius = " R"+number(self.radius) if self.radius else ""
        return f"{self.kind()} {number(self.width)} x {number(self.height)}{radius} / Z{number(self.depth)}"

    def volume(self, thickness):
        return (self.width*self.height-(4-math.pi)*self.radius**2)*self.depth


def validate(width, depth, thickness, features, tolerance):
    def um(value):
        n = round(value*1000)
        if n/1000 != value:
            raise ValueError("Use at most three decimal places in mm")
        return n

    if len(features) > 12:
        raise ValueError("Use up to 12 features per sheet")
    w, d, _ = map(um, (width, depth, thickness))
    if tolerance is not None:
        um(tolerance)
    previous = []
    for i,h in enumerate(features,1):
        for value in h.model_dump(exclude_none=True).values():
            if isinstance(value, float):
                um(value)
        if h.depth and h.depth >= thickness:
            raise ValueError("Blind depth must be below thickness. Omit depth for through holes")
        if isinstance(h, Hole):
            if h.recess:
                if (not h.outer or h.outer <= h.diameter or not h.recess_depth
                        or h.recess_depth >= (h.depth or thickness) or h.thread_pitch):
                    raise ValueError("Specify a larger outer diameter and a shallower recess on a plain hole")
            elif h.outer or h.recess_depth:
                raise ValueError("Choose counterbore or countersink")
            if h.thread_pitch and h.thread_pitch >= h.diameter:
                raise ValueError("Pitch must be smaller than nominal thread diameter")
        # Rounded rectangles with zero radius for pockets and zero core for circles.
        x,y = 2*um(h.x), 2*um(h.y)
        a,b = map(um,h.size())
        if min(x-a,2*w-x-a,y-b,2*d-y-b) <= 0:
            raise ValueError(f"H{i} touches or crosses the plate boundary")
        r = a if isinstance(h,Hole) else 2*um(h.radius)
        if r > min(a,b):
            raise ValueError("Pocket radius exceeds half the shorter side")
        a,b = a-r,b-r
        for j,(u,v,c,e,s) in enumerate(previous,1):
            dx,dy = max(0,abs(x-u)-a-c),max(0,abs(y-v)-b-e)
            if dx*dx+dy*dy <= (r+s)**2:
                raise ValueError(f"H{i} touches or overlaps H{j}")
        previous.append((x,y,a,b,r))


def outline(space,x,y,w,d,layer):
    space.add_lwpolyline([(x,y),(x+w,y),(x+w,y+d),(x,y+d)],close=True,
                         dxfattribs={"layer":layer})


def profile(width, depth, features):
    import ezdxf
    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    space = doc.modelspace()

    def layer(name, z=None):
        key = name if z is None else name+"_Z"+number(z)
        if key not in doc.layers:
            doc.layers.add(key)
        return key

    outline(space,0,0,width,depth,layer("OUTLINE"))
    for h in features:
        if isinstance(h,Pocket):
            points = [(h.x+x,h.y+y,b) for x,y,b in h.boundary(1)]
            space.add_lwpolyline(points,format="xyb",close=True,dxfattribs={"layer":layer(h.kind(),h.depth)})
            continue
        name = "THREAD_NOMINAL" if h.thread_pitch else ("BLIND" if h.depth else "HOLES")
        space.add_circle((h.x,h.y),h.diameter/2,dxfattribs={"layer":layer(name,h.depth)})
        if h.recess:
            space.add_circle((h.x,h.y),h.outer/2,dxfattribs={"layer":layer(h.kind(),h.recess_depth)})
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


def number(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def sheet(width, depth, thickness, holes, tolerance):
    fig = Figure(figsize=(420/25.4, 297/25.4))
    ax = fig.add_axes([0,0,1,1], xlim=(0,420), ylim=(0,297))
    ax.set_axis_off()
    ink, blue, gray = "#142b40", "#006681", "#577084"

    def label(x, y, value, size=10, color=ink, align="left", **kw):
        ax.text(x, y, value, fontsize=size, color=color, ha=align, va="center", **kw)

    def line(x, y, u, v, color=gray, style="-"):
        ax.plot([x,u], [y,v], color=color, linewidth=.65, linestyle=style)

    def box(x, y, w, h):
        ax.add_patch(Rectangle((x,y), w,h, fill=False, edgecolor=ink, linewidth=1.2))

    def dimension(a, b, value, vertical=False):
        ax.annotate("", xy=a, xytext=b, arrowprops=dict(arrowstyle="<->", color=blue,
                    shrinkA=0, shrinkB=0, lw=.8))
        label((a[0]+b[0])/2-(5 if vertical else 0), (a[1]+b[1])/2+(0 if vertical else 5),
              number(value), 10, blue, "center", rotation=90 if vertical else 0)

    box(8,8,404,281)
    label(17,276,"SCULTA    /    PLATE",18,weight="bold")
    label(403,276,"DESIGN REVIEW     /     mm     /     THIRD ANGLE",11,blue,"right")
    line(8,264,412,264)
    line(286,34,286,264)
    line(8,34,412,34)
    scale = min(195/(width+depth), 150/(depth+thickness))
    w,d,t = width*scale, depth*scale, thickness*scale
    x, y = 44, 55
    top, side = y+t+36, x+w+32
    box(x,top,w,d)
    box(x,y,w,t)
    box(side,y,d,t)
    label(x,top+d+22,"TOP",10,gray)
    label(x,44,"FRONT",10,gray)
    label(side,44,"RIGHT",10,gray)
    for u in (x,x+w):
        line(u,top+d,u,top+d+11)
    dimension((x,top+d+9),(x+w,top+d+9),width)
    for v in (top,top+d):
        line(x-11,v,x,v)
    dimension((x-9,top),(x-9,top+d),depth,True)
    for v in (y,y+t):
        line(x-11,v,x,v)
    dimension((x-9,y),(x-9,y+t),thickness,True)
    label(x,top-7,"O   (0, 0)",9,blue)
    label(295,249,"TOP FEATURES",12,weight="bold")
    label(295,238,"From O at lower left     /     +X right, +Y up",9,gray)
    columns = (296,348,403)
    for col, title in zip(columns, ("ID","CENTER X","CENTER Y")):
        label(col,224,title,10,blue,"left" if col==296 else "right")
    line(295,218,404,218)
    labels = []
    circles = [(x+h.x*scale,top+h.y*scale,max(h.size())*scale/2) for h in holes]
    for i,h in enumerate(holes,1):
        u,v,r = circles[i-1]
        rx,ry = (n*scale/2 for n in h.size())
        rect = isinstance(h,Pocket)
        bore = rx if rect else h.diameter*scale/2
        if rect:
            ax.fill([u+a*scale for a,b,_ in h.boundary()], [v+b*scale for a,b,_ in h.boundary()],
                    facecolor="none",edgecolor=ink,linewidth=1.2)
        else:
            ax.add_patch(Circle((u,v),bore,fill=False,edgecolor=ink,linewidth=1))
            if h.recess:
                ax.add_patch(Circle((u,v),rx,fill=False,edgecolor=ink,linewidth=1))
        line(u-rx-1,v,u+rx+1,v,blue)
        line(u,v-ry-1,u,v+ry+1,blue)
        roof = y+t
        floor = roof-(h.depth or thickness)*scale
        for center,half in ((u,rx),(side+h.y*scale,ry)):
            inner = half if rect else bore
            shoulder = roof if rect or not h.recess else roof-h.recess_depth*scale
            for sign in (-1,1):
                a,b = center+sign*inner,center+sign*half
                line(a,floor,a,shoulder,gray,"--")
                if shoulder < roof:
                    if h.recess == "counterbore":
                        line(a,shoulder,b,shoulder,gray,"--")
                        line(b,shoulder,b,roof,gray,"--")
                    else:
                        line(a,shoulder,b,roof,gray,"--")
            if h.depth:
                line(center-inner,floor,center+inner,floor,gray,"--")
        # Prefer a clear quadrant. Keep the coordinate table authoritative
        # when a dense pattern leaves no room for a readable identifier.
        for sx,sy in ((1,1),(-1,1),(1,-1),(-1,-1)):
            lx,ly = u+sx*(rx+5),v+sy*(ry+3)
            if not (x+4 < lx < x+w-4 and top+2 < ly < top+d-2):
                continue
            if any(math.hypot(lx-a,ly-b) < radius+4 for j,(a,b,radius) in enumerate(circles,1) if j != i):
                continue
            if any(abs(lx-a)<8 and abs(ly-b)<4 for a,b in labels):
                continue
            label(lx,ly,f"H{i}",8,blue,"center")
            labels.append((lx,ly))
            break
        row = 222-i*12
        label(296,row,f"H{i}")
        label(307,row-5,h.callout(),8,blue)
        for col,value in zip(columns[1:],(h.x,h.y)):
            label(col,row,number(value),10,ink,"right")
    label(295,69,"Z = depth from top    /    D = diameter",9,gray)
    if tolerance:
        label(224,21,"Linear only  ±"+number(tolerance)+" mm",10,blue)
    label(295,57,"PLATE SIZE    /    X x Y x Z",9,gray)
    label(295,45," x ".join(map(number,(width,depth,thickness))),12,weight="bold")
    label(17,21,"Use stated dimensions and hole coordinates. Do not scale this sheet.",11)
    label(403,21,"A3     /     NTS     /     01",10,blue,"right")
    data = io.BytesIO()
    fig.savefig(data, format="pdf")
    return data.getvalue()


def check_mesh_dimensions(index, feature, thickness):
    """Check cut spans at the drawing's 0.001 mm resolution before meshing."""
    from numpy import float32

    def span(label, lo, hi):
        # Both files store rounded endpoints. Distinct vertices alone do not
        # guarantee that their separation still matches the dimension callout.
        written = float(float32(hi)) - float(float32(lo))
        if round(written, 3) != round(hi-lo, 3):
            raise ValueError(f"H{index} {label} changes from {number(hi-lo)} to {written:.9g} mm "
                             "at STL/3MF precision. Set include_models=false for drawings only.")

    # The pocket contour and 128-segment rings include their axis extrema.
    for axis, center, size in zip("XY", (feature.x, feature.y), feature.size()):
        lo, hi = center-size/2, center+size/2
        span(f"{axis} span", lo, hi)
        if isinstance(feature, Pocket) and feature.radius:
            # Rounding the distance from an edge to its arc tangent can
            # change just one radius even when the full span is correct.
            span(f"corner radius along {axis} (low end)", lo, lo+feature.radius)
            span(f"corner radius along {axis} (high end)", hi-feature.radius, hi)
        elif isinstance(feature, Hole) and feature.recess:
            r = feature.diameter/2
            span(f"bore diameter along {axis}", center-r, center+r)
    if feature.depth:
        span("depth", thickness-feature.depth, thickness)
    if isinstance(feature, Hole) and feature.recess:
        span("recess depth", thickness-feature.recess_depth, thickness)


def plate_solid(width, depth, thickness, features):
    """Z=0 is the bottom. Every cut starts at the top face."""
    import manifold3d as md

    segments = 128
    # At 10,000 mm the default tolerance exceeds a 0.001 mm cut. Booleans
    # inherit the finer precision of their operands, so set it on the stock.
    solid = md.Manifold.cube((width, depth, thickness)).with_precision(md.MIN_RELATIVE_PRECISION)
    expected = width*depth*thickness
    # Area ratio for the inscribed regular polygon used by each circular cut.
    factor = math.sin(math.tau/segments)/(math.tau/segments)
    for index, h in enumerate(features, 1):
        check_mesh_dimensions(index, h, thickness)
        bottom = thickness-(h.depth or thickness)
        if isinstance(h, Pocket):
            contour = [(a,b) for a,b,_ in h.boundary()]
            cut = md.CrossSection([contour]).extrude(h.depth)
            solid = solid - cut.translate((h.x,h.y,bottom))
            expected -= h.volume(thickness)-math.pi*(1-factor)*h.radius**2*h.depth
        else:
            # Revolve one connected section so the shoulder and bore share a ring.
            r = h.diameter/2
            section = [(0., bottom), (r, bottom)]
            if h.recess:
                shoulder = thickness-h.recess_depth
                section.append((r, shoulder))
                if h.recess == "counterbore":
                    section.append((h.outer/2, shoulder))
                r = h.outer/2
            section.extend([(r, thickness), (0., thickness)])
            cut = md.CrossSection([section]).revolve(segments)
            solid = solid - cut.translate((h.x, h.y, 0.))
            expected -= factor*h.volume(thickness)
    if not math.isclose(solid.volume(), expected, rel_tol=1e-6, abs_tol=1e-10):
        raise ValueError("Plate mesh volume does not match the feature dimensions")
    return solid


def cad_kernel():
    try:
        import cadquery as cq
    except ImportError as exc:
        raise ValueError("Install tools/requirements-step.txt and restart MCP for STEP export") from exc

    return cq


def _step_cutter(cq, thickness, h):
    """Build the volume removed by one validated feature in the local plate frame."""
    depth = h.depth or thickness
    start = (h.x, h.y, thickness-depth)
    if isinstance(h, Hole):
        bore = cq.Solid.makeCylinder(h.diameter/2, depth, start)
        if not h.recess:
            return bore
        shoulder = (h.x, h.y, thickness-h.recess_depth)
        if h.recess == "counterbore":
            extra = cq.Solid.makeCylinder(h.outer/2, h.recess_depth, shoulder)
        else:
            extra = cq.Solid.makeCone(h.diameter/2, h.outer/2, h.recess_depth, shoulder)
        return bore.fuse(extra).clean()

    if h.width == h.height == 2*h.radius:
        # At full radius the four fillets would consume every straight edge.
        return cq.Solid.makeCylinder(h.radius, depth, start)
    wp = cq.Workplane("XY", origin=start)
    if h.kind() == "SLOT":
        angle = 0 if h.width > h.height else 90
        return wp.slot2D(max(h.size()), min(h.size()), angle).extrude(depth).val()
    tool = wp.rect(h.width, h.height).extrude(depth)
    if h.radius:
        tool = tool.edges("|Z").fillet(h.radius)
    return tool.val()


def build_plate(cq, width, depth, thickness, features):
    part = cq.Workplane("XY").box(width, depth, thickness, centered=False)
    if features:
        # Validation has already ruled out touching or intersecting footprints.
        tools = [_step_cutter(cq, thickness, h) for h in features]
        part = part.cut(cq.Compound.makeCompound(tools))
    return part


def _read_step_solid(cq, path):
    """Accept one solid, including a solid nested inside assembly groups."""
    # A solids() selection silently discards separate surfaces and curves.
    # Descend through groups only, stopping at each solid's own boundary.
    pending = list(cq.importers.importStep(str(path)).vals())
    part = None
    while pending:
        shape = pending.pop()
        kind = shape.ShapeType()
        if kind in ("Compound", "CompSolid"):
            pending.extend(shape)
        elif kind == "Solid" and part is None:
            part = shape
        else:
            raise ValueError(f"Expected one valid STEP solid. Found a separate {kind.lower()}. "
                             "Export the plate solid alone.")
    if part is None or not part.isValid():
        raise ValueError("Expected one valid STEP solid")
    return part


def step_bytes(width, depth, thickness, features):
    """Build analytic surfaces directly from dimensions and verify the STEP round trip."""
    from tempfile import TemporaryDirectory
    cq = cad_kernel()
    part = build_plate(cq, width, depth, thickness, features)
    expected = width*depth*thickness-sum(h.volume(thickness) for h in features)
    with TemporaryDirectory() as folder:
        path = Path(folder)/"plate.step"
        cq.exporters.export(part, str(path))
        reopened = _read_step_solid(cq, path)
        if not math.isclose(reopened.Volume(), expected, rel_tol=1e-7, abs_tol=1e-8):
            raise ValueError("STEP round-trip solid or volume check failed")
        return path.read_bytes()


def metric(value):
    rounded = round(value, 3)
    if not math.isfinite(value) or abs(value-rounded) > 1e-5:
        raise ValueError("Plate dimensions must resolve to 0.001 mm")
    return rounded


def classify(cut, thickness):
    bounds = cut.BoundingBox()
    if metric(bounds.zmax) != thickness:
        raise ValueError("Only features opening on the top face are supported")
    x = metric((bounds.xmin+bounds.xmax)/2)
    y = metric((bounds.ymin+bounds.ymax)/2)
    w,h = metric(bounds.xlen),metric(bounds.ylen)
    depth = metric(bounds.zlen)
    arcs = [(metric(2*e.radius()),metric(e.Center().z)) for e in cut.Edges()
            if e.geomType() == "CIRCLE"]
    diameters = sorted({d for d,z in arcs})
    if diameters and w == h == diameters[-1]:
        extra = {}
        if len(diameters) == 2:
            conical = any(f.geomType() == "CONE" for f in cut.Faces())
            shoulder = max(z for d,z in arcs if d == diameters[0])
            extra = dict(recess="countersink" if conical else "counterbore",
                         outer=w, recess_depth=metric(thickness-shoulder))
        elif len(diameters) != 1:
            raise ValueError("Multiple recesses on a hole are unsupported")
        return Hole(x=x, y=y, diameter=diameters[0],
                    depth=None if depth == thickness else depth, **extra)
    if len(diameters) > 1 or depth == thickness:
        raise ValueError("Expected a blind rectangular pocket with uniform corner radius")
    return Pocket(x=x,y=y,width=w,height=h,depth=depth,
                  radius=metric(diameters[0]/2) if arcs else 0.)


def split_plate(path):
    cq = cad_kernel()
    part = _read_step_solid(cq, path)
    box = part.BoundingBox()
    origin = [box.xmin,box.ymin,box.zmin]
    dims = [metric(n) for n in (box.xlen,box.ylen,box.zlen)]
    if min(dims) <= 0 or max(dims) > 10000:
        raise ValueError("Expected plate dimensions in (0, 10000] mm")
    local = part.translate(tuple(-v for v in origin))
    stock = cq.Solid.makeBox(*dims)
    removed = stock.cut(local)
    if not removed.isValid() or len(removed.Solids()) > 12:
        raise ValueError("Expected up to 12 independent features")
    return cq, dims, origin, local, removed


def recognize(path):
    cq, dims, origin, local, removed = split_plate(path)
    features = sorted((classify(c,dims[2]) for c in removed.Solids()),
                      key=lambda h:(isinstance(h,Pocket),h.y,h.x))
    validate(*dims, features, None)
    # A bounding box and a radius alone cannot distinguish arbitrary cutouts.
    rebuilt = build_plate(cq,*dims,features).val()
    for a,b in ((local,rebuilt),(rebuilt,local)):
        diff = a.cut(b)
        if not diff.isValid() or diff.Solids():
            raise ValueError("Reconstructed plate differs from STEP. Check side cuts, fillets or tapers")
    return dims, origin, features


# Signed stock axes (U, V, outward), with U cross V pointing out of the part.
FRAMES = ((1,2,3), (-1,2,-3), (2,3,1), (-2,3,-1), (-1,3,2), (1,3,-2))


def face_plan(path):
    from itertools import combinations

    cq, dims, origin, _, removed = split_plate(path)
    cuts = removed.Solids()
    candidates = [{} for cut in cuts]
    frames = {}

    def label(i):
        return ("+" if i > 0 else "-") + "XYZ"[abs(i)-1]

    def axis(i):
        return tuple(int(i == j)-int(i == -j) for j in (1,2,3))

    for u,v,n in FRAMES:
        face = label(n)
        w,d,t = (dims[abs(i)-1] for i in (u,v,n))
        start = tuple(length if -i in (u,v,n) else 0.
                      for i,length in enumerate(dims,1))
        plane = cq.Plane(start, xDir=axis(u), normal=axis(n))
        corner = [round(o+s+t*k, 6) for o,s,k in zip(origin,start,axis(n))]
        frames[face] = dict(face=face, u_axis=label(u), v_axis=label(v),
                            origin_x_mm=corner[0], origin_y_mm=corner[1], origin_z_mm=corner[2])
        for cut, options in zip(cuts,candidates):
            rotated = cut.transformShape(plane.fG)
            try:
                h = classify(rotated,t)
                validate(w,d,t,[h],None)
            except ValueError:
                continue
            # The cutter is already the expected removed solid in this frame.
            # Compare both differences without rebuilding and subtracting stock.
            expected = _step_cutter(cq, t, h)
            if not expected.isValid():
                raise ValueError("Invalid reconstructed feature")
            for a,b in ((expected,rotated),(rotated,expected)):
                diff = a.cut(b)
                if not diff.isValid() or diff.Solids():
                    break
            else:
                options[face] = dict(kind=h.kind(), u_mm=h.x, v_mm=h.y, depth_mm=h.depth or t,
                    **{key+"_mm":getattr(h,key,None) for key in
                       ("diameter","outer","recess_depth","width","height","radius")})

    if any(not options for options in candidates):
        raise ValueError("Unsupported or intersecting STEP features. No partial plan generated")
    chosen = next(group for size in range(7) for group in combinations(frames,size)
                  if all(any(face in options for face in group) for options in candidates))
    rows = []
    for options in candidates:
        face = next(f for f in chosen if f in options)
        rows.append(dict(setup=chosen.index(face)+1, **frames[face], **options[face],
                         possible_faces=" ".join(options)))
    rows.sort(key=lambda r:(r["setup"],r["v_mm"],r["u_mm"]))
    return dict(stock_mm=dims, faces=list(chosen), operations=rows, unit="mm",
                note="Geometry review only. Verify fixtures, reach and process order separately.")


def register(server, write_output, encode_plate, output_dir):
    @server.tool()
    def sculta_plate_drawing(
        width: Length, depth: Length, thickness: Length,
        holes: Annotated[list[Hole], Field(max_length=12)],
        pockets: Annotated[list[Pocket], Field(max_length=12)] | None = None,
        linear_tolerance: Length | None = None,
        include_step: bool = False,
        include_models: bool = False, nominal_thread_preview: bool = False,
    ) -> dict[str, object]:
        """Create an A3 review PDF, 1:1 top profile DXF and CSV for a rectangular plate.
        Centers in mm from lower left. Z depth from top. Omit depth for through holes.
        Use outer and recess_depth for recesses. Thread pitch is a nominal callout only.
        Set include_step for STEP and include_models for STL and 3MF. Pocket radius rounds XY corners. Threaded drawings require explicit
        nominal_thread_preview for smooth nominal holes. No tooling instructions."""
        features = holes+(pockets or [])
        validate(width,depth,thickness,features,linear_tolerance)
        threaded = any(h.thread_pitch for h in holes)
        if (include_models or include_step) and threaded and not nominal_thread_preview:
            raise ValueError("Threads need nominal_thread_preview=true for a smooth nominal bore, not a tap drill")
        models, mesh_volume = {}, None
        if include_models:
            models, mesh_volume = encode_plate(plate_solid(width,depth,thickness,features))
        if include_step:
            models["step"] = step_bytes(width,depth,thickness,features)
        stream = io.StringIO()
        table = csv.writer(stream)
        extended = bool(pockets or linear_tolerance or any(h.kind() != "THRU" for h in holes))
        extra = ["outer_mm","recess_depth_mm","pitch_mm","width_mm","height_mm",
                 "linear_tolerance_mm"] if extended else []
        rounded = any(h.radius for h in pockets or [])
        if rounded:
            extra.append("radius_mm")
        table.writerow(["id","x_mm","y_mm","diameter_mm","depth_mm","type",*extra])
        for i,h in enumerate(features,1):
            attrs = h.model_dump()
            values = [attrs.get(k) for k in ("outer","recess_depth","thread_pitch","width","height")]
            table.writerow([f"H{i}",h.x,h.y,attrs.get("diameter"),h.depth or thickness,h.kind(),
                            *([*values,linear_tolerance] if extended else []),
                            *([attrs.get("radius")] if rounded else [])])
        outputs = {"pdf":sheet(width,depth,thickness,features,linear_tolerance),
                   "dxf":profile(width,depth,features), "csv":stream.getvalue().encode(), **models}
        paths = {}
        try:
            for ext, data in outputs.items():
                prefix = "plate-nominal-preview" if threaded and ext in models else "plate"
                paths[ext] = write_output(prefix, ext, data)
        except Exception:
            for path in paths.values():
                Path(path).unlink(missing_ok=True)
            raise
        return dict(paths=paths, unit="mm", dimensions_xyz=[width,depth,thickness],
                    hole_count=len(holes), pocket_count=len(pockets or []),
                    mesh_volume_mm3=mesh_volume, nominal_thread_preview=(include_models or include_step) and threaded,
                    net_volume_mm3=None if threaded else
                    width*depth*thickness-sum(h.volume(thickness) for h in features))

    @server.tool()
    def sculta_step_plate(filename: str, draw: bool = True) -> dict[str, object]:
        """Recognize one axis-aligned rectangular STEP plate with top (+Z) cuts.
        Supply a single solid without standalone surfaces, curves or points.
        Return local millimeter dimensions and reusable sculta_plate_drawing inputs.
        Set draw=false for analysis only. No thread or tolerance inference."""
        path = step_input(filename)
        dims, origin, features = recognize(path)
        holes = [h for h in features if isinstance(h,Hole)]
        pockets = [h for h in features if isinstance(h,Pocket)]
        parameters = dict(width=dims[0],depth=dims[1],thickness=dims[2],
                          holes=[h.model_dump(exclude_none=True) for h in holes],
                          pockets=[p.model_dump() for p in pockets])
        result = sculta_plate_drawing(*dims,holes,pockets) if draw else None
        return dict(source=filename, origin_mm=origin, unit="mm", parameters=parameters,
                    paths=result["paths"] if draw else {},
                    note="Geometry only. Review hole purpose, tolerances and thread callouts.")

    def step_input(filename):
        path = output_dir()/filename
        if (Path(filename).name != filename or path.suffix.lower() not in {".step",".stp"}
                or path.is_symlink() or not path.is_file() or path.stat().st_size > 16*1024**2):
            raise ValueError("Use a regular STEP or STP basename up to 16 MiB in the output directory")
        return path

    @server.tool()
    def sculta_step_plan(filename: str, export_csv: bool = True) -> dict[str,object]:
        """Group independent STEP plate features by the fewest geometric entry faces.
        Supply a single solid without standalone surfaces, curves or points.
        U/V are measured from the listed world-space surface corner. Depth points inward."""
        result = face_plan(step_input(filename))
        rows = result["operations"]
        result["paths"] = {}
        if rows and export_csv:
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            result["paths"]["csv"] = write_output("face-plan","csv",stream.getvalue().encode())
        return result
