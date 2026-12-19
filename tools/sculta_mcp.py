"""Local Sculta tools for MCP clients. Keep stdout reserved for stdio."""
# SPDX-License-Identifier: GPL-3.0-or-later
import manifold3d as md
import numpy as np
import base64
import json
from mcp.types import CallToolResult, TextContent, ImageContent
from mesh_ops import arrays, render_views, repair_mesh, simplify_mesh
import argparse
from functools import lru_cache
import math
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "build" / "sculta-rattle"
OUTPUT = ROOT / "build" / "models"
server = FastMCP("Sculta", instructions="Z-up meshes. All distances are in the same user-selected unit. Return the saved path to the user.")
Size = Annotated[float, Field(gt=1e-9, le=1e12, allow_inf_nan=False)]
Radius = Annotated[float, Field(ge=0, le=1e12, allow_inf_nan=False)]
Z = Annotated[float, Field(ge=-1e12, le=1e12, allow_inf_nan=False)]
Segments = Annotated[int, Field(ge=3, le=128)]
Sides = Annotated[int, Field(ge=6, le=128)]
Format = Literal["obj", "stl"]


class ModelResult(BaseModel):
    path: str
    format: Format
    dimensions_xyz: list[float]
    vertices: int
    faces: int
    triangles: int
    bytes: int


def binary_stl(vertices, faces, count):
    data = bytearray(84 + count * 50)
    struct.pack_into("<I", data, 80, count)
    offset = 84
    for face in faces:
        a = vertices[face[0]]
        for i in range(1, len(face)-1):
            b, c = vertices[face[i]], vertices[face[i+1]]
            x, y, z = (q-p for p, q in zip(a, b))
            u, v, w = (q-p for p, q in zip(a, c))
            n = (y*w-z*v, z*u-x*w, x*v-y*u)
            length = math.hypot(*n)
            if not length:
                raise ValueError("Degenerate triangle")
            struct.pack_into("<12fH", data, offset, *(t/length for t in n), *a, *b, *c, 0)
            offset += 50
    return data


def geometry(shape, *args):
    if not CLI.is_file():
        raise ValueError("Build Sculta with make before starting the server")
    result = subprocess.run([str(CLI), shape, *map(str, args)], capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(f"Invalid {shape} parameters. Check radii, height and profile order.")
    vertices, faces = [], []
    for line in result.stdout.splitlines():
        tag, *values = line.split()
        if tag == b"v":
            vertices.append(tuple(map(float, values)))
        elif tag == b"f":
            faces.append([int(x)-1 for x in values])
    if not vertices or not faces:
        raise ValueError("No geometry returned")
    return vertices, faces, result.stdout


def generate(shape, fmt, *args):
    vertices, faces, raw = geometry(shape,*args)
    data = raw if fmt == "obj" else binary_stl(vertices,faces,sum(len(f)-2 for f in faces))
    return save(shape,fmt,vertices,faces,data)


def save(shape,fmt,vertices,faces,data):
    triangles = sum(len(f)-2 for f in faces)
    dimensions = [max(axis)-min(axis) for axis in zip(*vertices)]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=OUTPUT, prefix=shape+"-", suffix="."+fmt, delete=False) as out:
        try:
            out.write(data)
            out.flush()
        except OSError:
            Path(out.name).unlink(missing_ok=True)
            raise
    return ModelResult(path=out.name, format=fmt, dimensions_xyz=dimensions, vertices=len(vertices),
                faces=len(faces), triangles=triangles, bytes=len(data))


@server.tool()
def sculta_box(width: Size, depth: Size, height: Size, format: Format = "obj") -> ModelResult:
    """Save a centered rectangular solid."""
    return generate("box", format, width, depth, height)


@server.tool()
def sculta_frustum(base_x: Size, base_y: Size, top_x: Size, top_y: Size, height: Size,
                   format: Format = "obj") -> ModelResult:
    """Save a tapered solid with rectangular bottom and top."""
    return generate("frustum", format, base_x, base_y, top_x, top_y, height)


@server.tool()
def sculta_cylinder(radius: Size, height: Size, segments: Segments = 64, format: Format = "obj") -> ModelResult:
    """Save a closed cylinder along Z."""
    return generate("cyl", format, radius, height, segments)


@server.tool()
def sculta_cone(base_radius: Radius, top_radius: Radius, height: Size,
                segments: Segments = 64, format: Format = "obj") -> ModelResult:
    """Save a cone or circular frustum. At most one end may have zero radius."""
    return generate("cone", format, base_radius, top_radius, height, segments)


@server.tool()
def sculta_pipe(outer_radius: Size, inner_radius: Size, height: Size,
                segments: Sides = 64, format: Format = "obj") -> ModelResult:
    """Save a hollow pipe. Radii, wall thickness and height must exceed 1e-6."""
    return generate("pipe", format, outer_radius, inner_radius, height, segments)


@server.tool()
def sculta_sphere(radius: Size, longitude: Annotated[int, Field(ge=4, le=96)] = 64,
                  latitude: Annotated[int, Field(ge=3, le=48)] = 32, format: Format = "obj") -> ModelResult:
    """Save a UV sphere centered on the origin."""
    return generate("sphere", format, radius, longitude, latitude)


@server.tool()
def sculta_torus(major_radius: Size, minor_radius: Size,
                 major_segments: Annotated[int, Field(ge=6, le=96)] = 64,
                 minor_segments: Annotated[int, Field(ge=4, le=48)] = 32, format: Format = "obj") -> ModelResult:
    """Save a ring torus with major radius greater than minor radius."""
    return generate("torus", format, major_radius, minor_radius, major_segments, minor_segments)


@server.tool()
def sculta_revolve(profile: Annotated[list[tuple[Size, Z]], Field(min_length=2, max_length=256)],
                   segments: Sides = 64, format: Format = "obj") -> ModelResult:
    """Revolve [radius, z] pairs in strictly increasing Z order and close both ends."""
    return generate("revolve", format, segments, *(x for pair in profile for x in pair))


Vector = tuple[Z, Z, Z]


class Part(BaseModel, extra="forbid"):
    op: Literal["base", "union", "difference", "intersection"]
    shape: Literal["box", "cylinder", "cone", "pipe", "sphere", "torus", "model",
                   "hole", "counterbore", "countersink", "slot", "text", "outline", "stroke"]
    dimensions: Annotated[list[Radius], Field(max_length=4)] = Field(default_factory=list)
    filename: str | None = None
    segments: Annotated[int, Field(ge=6, le=256)] = 64
    translate: Vector = (0, 0, 0)
    rotate_deg: Vector = (0, 0, 0)
    scale: tuple[Size, Size, Size] = (1, 1, 1)
    text: Annotated[str, Field(max_length=64)] | None = None
    contours: Annotated[list[Annotated[list[tuple[Z,Z]], Field(min_length=3,max_length=4096)]],
                        Field(max_length=64)] = Field(default_factory=list)
    path: Annotated[list[Vector], Field(max_length=128)] = Field(default_factory=list)
    pitch: Vector | None = None
    copies: Annotated[int, Field(ge=1, le=64)] = 1


class PartResult(ModelResult):
    volume: float


def model_path(name, max_bytes):
    if not name or Path(name).name != name or Path(name).suffix.lower() not in (".obj", ".stl"):
        raise ValueError("Use an OBJ or binary STL basename in the output directory")
    path = OUTPUT / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > max_bytes:
        raise ValueError(f"Expected a regular model file up to {max_bytes} bytes")
    return path


def read_model(name):
    path = model_path(name, 16*1024**2)
    data = path.read_bytes()
    if path.suffix.lower() == ".stl":
        if len(data) < 84 or len(data) != 84 + 50*struct.unpack_from("<I",data,80)[0]:
            raise ValueError("Invalid binary STL")
        index, faces = {}, []
        for record in struct.iter_unpack("<12x9f2x", memoryview(data)[84:]):
            faces.append([index.setdefault(record[i:i+3],len(index)) for i in (0,3,6)])
        return list(index), faces
    vertices, faces = [], []
    for line in data.splitlines():
        fields = line.split(b"#",1)[0].split()
        if not fields:
            continue
        tag, *values = fields
        if tag == b"v":
            if len(values) != 3:
                raise ValueError("Expected XYZ coordinates")
            vertices.append(tuple(map(float,values)))
        elif tag == b"f":
            ids = [int(x.split(b"/")[0]) for x in values]
            face = [i-1 if i>0 else len(vertices)+i for i in ids]
            if len(face) not in (3,4) or min(face)<0 or max(face)>=len(vertices):
                raise ValueError("Expected triangles or convex quads with valid indices")
            faces.append(face)
        if len(vertices)>500000 or len(faces)>500000:
            raise ValueError("Model too large")
    return vertices, faces


class Inspection(BaseModel):
    filename: str
    dimensions_xyz: list[float]
    bounds_min: list[float]
    bounds_max: list[float]
    vertices: int
    unused_vertices: int
    triangles: int
    surface_area: float
    volume: float | None
    boundary_edges: int
    nonmanifold_edges: int
    winding_conflicts: int
    degenerate_triangles: int
    solid_check_passed: bool
    deviation_xyz: list[float] | None
    dimensions_match: bool | None
    issues: list[str]


def analysis_mesh(filename):
    """Read up to 500k triangles. Preserve OBJ indices and weld exact STL positions."""
    if Path(filename).suffix.lower() != ".stl":
        return arrays(*read_model(filename), limit=500000)
    path = model_path(filename, 84 + 50*500000)
    with path.open("rb") as stream:
        header = stream.read(84)
        if len(header) != 84:
            raise ValueError("Missing binary STL header")
        count = struct.unpack_from("<I", header, 80)[0]
        if not 1 <= count <= 500000:
            raise ValueError("Expected 1 to 500000 STL triangles")
        records = np.fromfile(stream, dtype=np.dtype([
            ("normal", "<f4", 3), ("xyz", "<f4", (3, 3)), ("attr", "<u2")
        ]), count=count)
        if len(records) != count or stream.read(1):
            raise ValueError("Invalid binary STL length")
    xyz = records["xyz"].reshape(-1, 3)
    if not np.isfinite(xyz).all() or np.max(np.abs(xyz)) > 1e15:
        raise ValueError("Invalid or excessive coordinates")
    points, ids = np.unique(xyz, axis=0, return_inverse=True)
    return np.ascontiguousarray(points, dtype=np.float64), ids.reshape(-1, 3).astype(np.int64)


def edge_counts(triangles, vertex_count):
    # Encode undirected edges in one integer each. Sum the direction signs
    # for each unique edge to detect neighbors traversing it the same way.
    a = triangles.reshape(-1)
    b = triangles[:, [1, 2, 0]].reshape(-1)
    keys = np.minimum(a, b) * vertex_count + np.maximum(a, b)
    order = keys.argsort()
    keys = keys[order]
    start = np.r_[0, np.flatnonzero(keys[1:] != keys[:-1]) + 1]
    counts = np.diff(np.r_[start, len(keys)])
    balance = np.add.reduceat(np.where(a < b, 1, -1)[order], start)
    return (int(np.count_nonzero(counts == 1)),
            int(np.count_nonzero(counts > 2)),
            int(np.count_nonzero((counts == 2) & (balance != 0))))


@server.tool()
def sculta_inspect(filename: str, expected_xyz: tuple[float, float, float] | None = None,
                   tolerance: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 1e-6) -> Inspection:
    """Read an OBJ or binary STL basename in the output directory without changing it.
    Measure the mesh and check edge incidence, orientation and optional XYZ extents.
    Tolerance is absolute in model units. Null volume means the solid check failed.
    """
    return inspect_mesh(filename, *analysis_mesh(filename), expected_xyz, tolerance)


def inspect_mesh(filename, points, tri, expected_xyz, tolerance):
    if expected_xyz is not None and not all(math.isfinite(x) and x >= 0 for x in expected_xyz):
        raise ValueError("Expected dimensions must be finite and nonnegative")
    used = np.unique(tri)
    lo, hi = points[used].min(axis=0), points[used].max(axis=0)
    size = hi - lo
    delta = None if expected_xyz is None else size - expected_xyz
    boundary, nonmanifold, winding = edge_counts(tri, len(points))
    area = 0.0
    degenerate = 0
    for start in range(0, len(tri), 32768):
        chunk = tri[start:start+32768]
        a, b, c = (points[chunk[:, i]] for i in range(3))
        lengths = np.linalg.norm(np.cross(b-a, c-a), axis=1)
        degenerate += int(np.count_nonzero(lengths == 0))
        area += float(lengths.sum()) / 2
    issues = [name for name, count in (
        ("boundary_edges", boundary), ("nonmanifold_edges", nonmanifold),
        ("winding_conflicts", winding), ("degenerate_triangles", degenerate)) if count]
    volume = None
    if not issues:
        solid = md.Manifold(md.Mesh64(points, tri.astype(np.uint64)))
        try:
            check_solid(solid)
        except ValueError:
            issues.append("invalid_solid_or_nonpositive_volume")
        else:
            volume = solid.volume()
    return Inspection(
        filename=filename, dimensions_xyz=size.tolist(), bounds_min=lo.tolist(),
        bounds_max=hi.tolist(), vertices=len(points), unused_vertices=len(points)-len(used),
        triangles=len(tri), surface_area=area, volume=volume, boundary_edges=boundary,
        nonmanifold_edges=nonmanifold, winding_conflicts=winding,
        degenerate_triangles=degenerate, solid_check_passed=volume is not None,
        deviation_xyz=None if delta is None else delta.tolist(),
        dimensions_match=None if delta is None else bool(np.all(np.abs(delta) <= tolerance)),
        issues=issues)


CUTTERS = {"hole": 2, "counterbore": 4, "countersink": 4, "slot": 3}


def cutter(step, primitive):
    d = step.dimensions
    if step.op != "difference" or len(d) != CUTTERS[step.shape] or min(d) <= 1e-9:
        raise ValueError("Machining requires difference and positive dimensions")
    # Local origin lies on the entry surface. Cut in the -Z direction.
    def cylinder(radius, depth):
        return primitive("cylinder", (radius, depth), step.segments).translate((0,0,-depth/2))

    if step.shape == "slot":
        length, width, depth = d
        if length <= width or step.segments % 4:
            raise ValueError("Slot length must exceed width and segments must be divisible by four")
        end = cylinder(width/2, depth)
        dx = (length-width)/2
        return md.Manifold.batch_hull([end.translate((x,0,0)) for x in (-dx,dx)])
    radius, depth = d[:2]
    shaft = cylinder(radius, depth)
    if step.shape == "hole":
        return shaft
    outer, recess = d[2:]
    if outer <= radius or recess >= depth:
        raise ValueError("Recess must be wider and shallower than the hole")
    if step.shape == "counterbore":
        return shaft + cylinder(outer, recess)
    cone = primitive("cone", (radius,outer,recess), step.segments)
    return shaft + cone.translate((0,0,-recess/2))


def lettering(text, height):
    from matplotlib import font_manager as fm
    from matplotlib.path import Path as Outline
    from matplotlib.textpath import TextToPath

    if not text or not text.strip() or not text.isprintable():
        raise ValueError("Supply a printable single line")
    for family in ("DejaVu Sans", "Noto Sans CJK SC", "Noto Sans CJK JP",
                   "Microsoft YaHei", "PingFang SC", "SimHei"):
        try:
            path = fm.findfont(fm.FontProperties(family=[family]), fallback_to_default=False)
        except ValueError:
            continue
        font = fm.get_font(path)
        if all(font.get_char_index(ord(c)) for c in text):
            break
    else:
        raise ValueError("Missing glyphs. Install Noto Sans CJK and refresh the font cache")
    vertices, codes = TextToPath().get_text_path(fm.FontProperties(fname=path), text, ismath=False)
    contours = Outline(np.asarray(vertices)*4, codes).to_polygons()
    if not contours:
        raise ValueError("No glyph outlines")
    points = np.vstack(contours)
    center = (points.min(axis=0)+points.max(axis=0))/2
    factor = height / np.ptp(points[:,1])
    return md.CrossSection.non_zero([(ring-center)*factor for ring in contours])


def carving(step):
    if step.op not in ("difference","union"):
        raise ValueError("Choose difference for engraving or union for embossing")
    d = step.dimensions
    if step.shape == "text" and len(d)==2 and not step.contours and min(d)>1e-9:
        section = lettering(step.text,d[0])
    elif step.shape == "outline" and len(d)==1 and step.contours and not step.text and d[0]>1e-9:
        if sum(map(len,step.contours)) > 4096:
            raise ValueError("Limit outlines to 4096 points")
        section = md.CrossSection.even_odd([np.asarray(r) for r in step.contours])
    else:
        raise ValueError("Use text [height,depth] or outline [depth] with closed XY contours")
    if section.is_empty() or section.num_vert()>50000:
        raise ValueError("Empty or overly detailed engraving")
    depth = d[-1]
    return section.extrude(depth).translate((0,0,-depth if step.op=="difference" else 0))


def stroke(step, primitive):
    if step.op not in ("difference","union") or len(step.dimensions)!=1 or len(step.path)<2:
        raise ValueError("Stroke requires [radius], a 3D path and difference or union")
    radius = step.dimensions[0]
    if radius <= 1e-9 or step.segments % 4:
        raise ValueError("Use positive radius and segments divisible by four")
    if len(step.path)*step.segments**2*step.copies > 500000:
        raise ValueError("Reduce stroke segments, copies or path length")
    ball = primitive("sphere",(radius,),step.segments)
    balls = [ball.translate(p) for p in step.path]
    spans = []
    for i in range(1,len(balls)):
        if step.path[i] == step.path[i-1]:
            raise ValueError("Repeated consecutive stroke points")
        spans.append(md.Manifold.batch_hull(balls[i-1:i+1]))
    return md.Manifold.batch_boolean(spans,md.OpType.Add)


def operand(step, primitive):
    if step.path and step.shape != "stroke":
        raise ValueError("Only strokes take a path")
    if step.shape != "model" and step.filename is not None:
        raise ValueError("Only models take filenames")
    if step.shape not in ("text","outline") and (step.text is not None or step.contours):
        raise ValueError("Unexpected engraving data")
    if step.shape == "stroke":
        solid = stroke(step,primitive)
    elif step.shape in CUTTERS:
        solid = cutter(step,primitive)
    elif step.shape in ("text","outline"):
        solid = carving(step)
    elif step.shape == "model":
        if step.dimensions:
            raise ValueError("Use scale to resize imported models")
        solid = from_mesh(*read_model(step.filename))
    else:
        solid = primitive(step.shape,tuple(step.dimensions),step.segments)
    return solid.scale(step.scale).rotate(step.rotate_deg).translate(step.translate)


def make_primitive(shape, dimensions, segments):
    counts = {"box":3, "cylinder":2, "cone":3, "pipe":3, "sphere":1, "torus":2}
    if len(dimensions) != counts[shape]:
        raise ValueError("Incorrect dimensions")
    args = list(dimensions)
    if shape != "box":
        args.append(segments)
    if shape in ("torus","sphere"):
        args.append(max(4,segments//2))
    vertices, faces, _ = geometry(shape,*args)
    return from_mesh(vertices,faces)


def from_mesh(vertices, faces):
    triangles = [(f[0],f[i],f[i+1]) for f in faces for i in range(1,len(f)-1)]
    points = np.asarray(vertices,dtype=np.float64)
    if not triangles or len(triangles)>500000 or not np.isfinite(points).all():
        raise ValueError("Expected finite geometry up to 500000 triangles")
    solid = md.Manifold(md.Mesh64(points,np.asarray(triangles,dtype=np.uint64)))
    check_solid(solid)
    return solid


def check_solid(solid):
    if solid.status() != md.Error.NoError or solid.is_empty():
        raise ValueError("Expected a closed oriented solid and a nonempty result")
    if solid.num_tri()>500000 or not math.isfinite(solid.volume()) or solid.volume()<=0:
        raise ValueError("Check winding, volume or triangle budget")


@server.tool()
def sculta_compose(steps: Annotated[list[Part], Field(min_length=1,max_length=64)],
                   format: Format = "obj") -> PartResult:
    """Start with one base, then union/difference/intersection in order.
    Dimensions: box [x,y,z], cylinder [r,h], pipe [outer,inner,h], cone [r0,r1,h],
    sphere [r], torus [major,minor]. Primitives centered at origin. For model,
    use filename (OBJ/binary STL basename in output directory), no dimensions.
    Scale, rotate XYZ degrees, translate, then distribute copies around world Z.
    Use pitch [dx,dy,dz] for linear copies instead. Place local origin on the surface.
    Difference cuts down -Z: hole [r,depth], counterbore or countersink [r,depth,
    outer_r,recess_depth], slot [overall_length,width,depth] along X.
    For engraving use shape text [height,depth] plus text (centered), or outline
    [depth] plus contours (XY rings, even-odd). Union raises these along +Z.
    Stroke [radius] sweeps a ball along a 3D center path of XYZ triples for grooves or beads.
    Saves a new file. Use cutters longer than stock for through holes.
    """
    if steps[0].op != "base" or steps[0].copies != 1 or sum(s.copies for s in steps)>128:
        raise ValueError("Start with a single base and use at most 128 instances")
    if any(s.pitch is not None and (s.copies < 2 or not any(s.pitch)) for s in steps):
        raise ValueError("Linear arrays need multiple copies and nonzero pitch")
    primitive = lru_cache(maxsize=8)(make_primitive)
    result = operand(steps[0],primitive)
    check_solid(result)
    for step in steps[1:]:
        if step.op == "base":
            raise ValueError("Only the first step can be base")
        part = operand(step,primitive)
        if part.num_tri()*step.copies > 1000000:
            raise ValueError("Reduce segments or copies")
        tool = part
        if step.copies > 1:
            tools = [part.translate(tuple(i*x for x in step.pitch)) if step.pitch
                     else part.rotate((0,0,360*i/step.copies)) for i in range(step.copies)]
            tool = md.Manifold.batch_boolean(tools,md.OpType.Add)
        feature = step.shape in CUTTERS or step.shape in ("text","outline","stroke")
        if feature:
            check_solid(tool)
            before = result.volume()
            if step.op == "union":
                separate_area = result.surface_area() + tool.surface_area()
        if step.op == "union":
            result = result + tool
        elif step.op == "difference":
            result = result - tool
        else:
            result = result ^ tool
        check_solid(result)
        if feature and step.op == "union" and result.surface_area() >= separate_area*(1-1e-12):
            raise ValueError("Relief must touch the workpiece over a surface")
        if feature and result.volume() == before:
            raise ValueError("Feature had no effect. Check the surface position and direction")
    mesh = result.to_mesh64()
    vertices = mesh.vert_properties[:,:3].tolist()
    faces = mesh.tri_verts.tolist()
    if format == "obj":
        data = ("".join(f"v {x} {y} {z}\n" for x,y,z in vertices)
                + "".join(f"f {a+1} {b+1} {c+1}\n" for a,b,c in faces)).encode()
    else:
        data = binary_stl(vertices,faces,len(faces))
    saved = save("assembly",format,vertices,faces,data)
    return PartResult(**saved.model_dump(), volume=result.volume())


class ProcessResult(ModelResult):
    original_triangles: int
    added_patch_triangles: int
    volume: float
    relative_volume_change: float | None


def validate_mesh(points, triangles):
    if not len(triangles) or not np.isfinite(points).all():
        raise ValueError("Invalid output mesh")
    if any(edge_counts(triangles.astype(np.int64), len(points))):
        raise ValueError("Mesh must be closed and consistently oriented")
    a, b, c = points[triangles].transpose(1, 0, 2)
    if not np.all(np.any(np.cross(b-a, c-a) != 0, axis=1)):
        raise ValueError("Degenerate triangles detected")
    solid = md.Manifold(md.Mesh64(np.ascontiguousarray(points, dtype=np.float64),
                                  np.ascontiguousarray(triangles, dtype=np.uint64)))
    check_solid(solid)
    return solid


def save_processed(name, fmt, p, f, original_count, patches=0, source=None, limit=None):
    if fmt == "stl":
        # Validate the coordinates actually represented by binary STL.
        p = p.astype(np.float32).astype(np.float64)
        if len(np.unique(p, axis=0)) != len(p):
            raise ValueError("STL precision merges vertices. Use OBJ.")
    solid = validate_mesh(p, f)
    change = None
    if source is not None:
        if sorted(x.genus() for x in source.decompose()) != sorted(x.genus() for x in solid.decompose()):
            raise ValueError("Reduction changed shell topology. Increase target_triangles.")
        change = abs(solid.volume()/source.volume()-1)
        if change > limit:
            raise ValueError(f"Volume change {change:.3%} exceeds {limit:.3%}. Increase target_triangles.")
    v, faces = p.tolist(), f.tolist()
    if fmt == "obj":
        data = ("".join(f"v {x} {y} {z}\n" for x,y,z in v)
                + "".join(f"f {a+1} {b+1} {c+1}\n" for a,b,c in faces)).encode()
    else:
        data = binary_stl(v, faces, len(faces))
    if fmt == "obj" and len(data) > 16*1024**2:
        raise ValueError("Output exceeds the inspection limit. Choose STL or reduce triangle count.")
    result = save(name, fmt, v, faces, data)
    return ProcessResult(**result.model_dump(), original_triangles=original_count,
                         added_patch_triangles=patches, volume=solid.volume(),
                         relative_volume_change=change)


@server.tool()
def sculta_repair(filename: str, fill_small_holes: bool = False, format: Format = "obj") -> ProcessResult:
    """Repair a single shell in the output folder. Weld exact positions, remove duplicate
    and zero-area triangles, fix winding. Opt in to closing triangular and quad openings.
    Save a new file only if the solid check passes. Up to 100000 input triangles."""
    p, f = arrays(*read_model(filename))
    points, faces, patches = repair_mesh(p, f, fill_small_holes)
    return save_processed("repaired", format, points, faces, len(f), patches)


@server.tool()
def sculta_simplify(filename: str, target_triangles: Annotated[int, Field(ge=4, le=499999)],
                    max_volume_change: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = 0.02,
                    format: Format = "obj") -> ProcessResult:
    """Reduce a closed mesh with quadric error metrics. Target is approximate.
    Reject changed shell genera or excessive absolute relative volume change (default 2%).
    Use a basename in the output directory. Saves a new file."""
    p, f = analysis_mesh(filename)
    source = validate_mesh(p, f)
    points, faces = simplify_mesh(p, f, target_triangles)
    return save_processed("lod", format, points, faces, len(f), source=source, limit=max_volume_change)


@server.tool()
def sculta_render(filename: str, view_size: Annotated[int, Field(ge=128, le=768)] = 384,
                  inspect: bool = False, expected_xyz: tuple[float, float, float] | None = None,
                  tolerance: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 1e-6) -> CallToolResult:
    """Render a local mesh basename in front, right, top and isometric views.
    Return the PNG directly for visual inspection and save a local copy. Up to 500000 triangles.
    Set inspect=true or supply expected_xyz to include measurements and topology checks."""
    p, f = analysis_mesh(filename)
    report = None
    if inspect or expected_xyz is not None:
        report = inspect_mesh(filename, p, f, expected_xyz, tolerance).model_dump()
    data = render_views(p, f, view_size)
    with tempfile.NamedTemporaryFile(dir=OUTPUT, prefix="views-", suffix=".png", delete=False) as out:
        out.write(data)
    return CallToolResult(structuredContent=report, content=[
        TextContent(type="text", text=out.name),
        ImageContent(type="image", mimeType="image/png", data=base64.b64encode(data).decode("ascii")),
    ] + ([TextContent(type="text", text=json.dumps(report))] if report else []))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    OUTPUT = parser.parse_args().output_dir.resolve()
    server.run(transport="stdio")
