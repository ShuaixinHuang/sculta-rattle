"""Local Sculta tools for MCP clients. Keep stdout reserved for stdio."""
# SPDX-License-Identifier: GPL-3.0-or-later
import manifold3d as md
import numpy as np
import base64
import json
from mcp.types import CallToolResult, TextContent, ImageContent
from mesh_ops import (arrays, face_normals, measurement_origin, render_views, repair_mesh,
                      signed_volume, simplify_mesh, triangle_normals, write_obj_mesh)
from mesh_transform import transform_model
from section_export import section_bytes, slice_mesh
from assembly_motion import sweep
from assembly import Axis, Instance, place, check_pairs, layout, export_geometry, bill
import mechanical
import planetary_motion
import slider_crank
import four_bar
import radial_cam
import three_mf
import plate_drawing
import argparse
from array import array
from collections import OrderedDict
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
from threading import Lock
from itertools import product
from functools import lru_cache
import math
import os
import re
import struct
import sys
import subprocess
import tempfile
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "build" / "sculta-rattle"
if os.name == "nt" and CLI.with_suffix(".exe").is_file():
    CLI = CLI.with_suffix(".exe")
OUTPUT = ROOT / "build" / "models"
MAX_MESH_COORD = 1e15
_OBJ_VERTEX_LIMIT = 500000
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


_STL_RECORD = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])
_STL_MIX = np.uint64(0x9E3779B97F4A7C15)


def _stl_words(xyz):
    # Together these words retain all 12 bytes of each float32 position.
    return xyz[:, :2].view(np.uint64)[:, 0], xyz[:, 2].view(np.uint32)


def _stl_keys(xy, z):
    keys = np.multiply(z, _STL_MIX, dtype=np.uint64)
    keys ^= xy
    return keys


def _stl_vertices_distinct(xyz):
    """Check finite float32 triples without changing the signs of exported zeros."""
    if len(xyz) < 2:
        return True
    normalized = xyz.copy()
    normalized[normalized == 0] = 0
    # Pack X and Y, then mix Z into both halves of a single sortable integer.
    # Distinct keys prove the triples differ. A repeated key is inconclusive,
    # so compare all 12 bytes before rejecting any export.
    keys = _stl_keys(*_stl_words(normalized))
    keys.sort()
    if not np.any(keys[1:] == keys[:-1]):
        return True
    del keys
    return len(np.unique(normalized.view("V12"))) == len(xyz)


def stl_points(vertices):
    # STL has no indices. Its float32 coordinates must distinguish each vertex.
    with np.errstate(over="ignore"):
        xyz = np.asarray(vertices, dtype=np.float32, order="C")
    if not np.isfinite(xyz).all() or not _stl_vertices_distinct(xyz):
        raise ValueError("STL precision loses vertex coordinates. Move closer to origin or use OBJ.")
    # Allocate the working float64 positions after releasing the sort buffers.
    return xyz.astype(np.float64)


class _STLOrientationError(ValueError):
    """Float32 rounding turned a triangle normal by at least 90 degrees."""


def _stl_normal_error(points):
    """Upper bound on the change of an unnormalized face normal."""
    # Each coordinate moves by at most u*m, including subnormals. A rounded
    # edge thus has length <= 2*sqrt(3)*m and changes by <= 2*sqrt(3)*u*m.
    # Expanding the cross product bounds its change by (24*u + 12*u²)*m².
    u = 2.0**-24
    m = max(-float(points.min()), float(points.max()), float(np.finfo(np.float32).tiny))
    return 32*u*m*m


def binary_stl(vertices, faces, count, *, rounded=None):
    """Encode the validated float32 positions, keeping the original face directions."""
    original = np.asarray(vertices, dtype=np.float64)
    points = stl_points(original) if rounded is None else rounded
    normal_error = 0. if np.array_equal(original, points) else _stl_normal_error(points)
    if not isinstance(faces, np.ndarray) or faces.ndim != 2 or faces.shape[1] != 3:
        # CLI primitives can mix triangles and quads. Keep their fan order.
        faces = np.fromiter(((f[0], f[i], f[i+1]) for f in faces
                             for i in range(1, len(f)-1)), dtype=(np.int64, 3))
    if len(faces) != count:
        raise ValueError("STL triangle count mismatch")
    data = bytearray(84 + count * _STL_RECORD.itemsize)
    struct.pack_into("<I", data, 80, count)
    records = np.frombuffer(data, dtype=_STL_RECORD, offset=84)
    # Compute normals in float64 from the rounded positions. Limit temporary
    # arrays to one batch and write directly into the zeroed output buffer.
    batch_size = 16384
    for start in range(0, count, batch_size):
        batch = slice(start, start + batch_size)
        corners = points[faces[batch]]
        a, b, c = corners.transpose(1, 0, 2)
        normals = face_normals(a, b, c)
        lengths = np.linalg.norm(normals, axis=1)
        shortest = lengths.min()
        if shortest == 0:
            raise ValueError("Degenerate triangle at STL precision. Use OBJ.")
        if shortest <= normal_error:
            # A corner can cross the opposite edge without merging vertices
            # or changing volume. A normal longer than the error bound
            # cannot turn 90 degrees, so only recheck the remaining faces.
            check = lengths <= normal_error
            u, v, w = original[faces[batch][check]].transpose(1, 0, 2)
            before = face_normals(u, v, w)
            if np.any(np.einsum("ij,ij->i", before, normals[check]) <= 0):
                raise _STLOrientationError("Triangle loses its orientation at STL precision. "
                                           "Move closer to the origin or use OBJ.")
        records["normal"][batch] = normals / lengths[:, None]
        records["corners"][batch] = corners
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
    data = raw
    if fmt == "stl":
        rounded = stl_points(vertices)
        data = binary_stl(vertices, faces, sum(len(f)-2 for f in faces), rounded=rounded)
        vertices = rounded
    return save(shape,fmt,vertices,faces,data)


def write_output(prefix, suffix, data):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=OUTPUT, prefix=prefix+"-", suffix="."+suffix,
                                         delete=False) as out:
            path = Path(out.name)
            if out.write(data) != len(data):
                raise OSError("Incomplete output")
        return str(path)
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def save(shape,fmt,vertices,faces,data):
    triangles = (len(faces)*(faces.shape[1]-2) if isinstance(faces, np.ndarray)
                 else sum(len(f)-2 for f in faces))
    dimensions = np.ptp(vertices, axis=0).tolist()
    filename = write_output(shape,fmt,data)
    return ModelResult(path=filename, format=fmt, dimensions_xyz=dimensions, vertices=len(vertices),
                faces=len(faces), triangles=triangles, bytes=len(data))


def encode_mesh(fmt, points, triangles, *, rounded=None):
    """Encode original mesh coordinates, reusing any validated STL rounding."""
    if fmt == "stl":
        return binary_stl(points, triangles, len(triangles), rounded=rounded)
    stream = BytesIO()
    write_obj_mesh(stream, points, triangles)
    return stream.getvalue()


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
                   "hole", "counterbore", "countersink", "slot", "text", "outline", "stroke",
                   "round_box", "chamfer_box", "heightmap"]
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
    wrap_radius: Size | None = None
    pitch: Vector | None = None
    copies: Annotated[int, Field(ge=1, le=64)] = 1


class PartResult(ModelResult):
    volume: float


def model_path(name, limit, analysis):
    if not name or Path(name).name != name or Path(name).suffix.lower() not in (".obj", ".stl"):
        raise ValueError("Use an OBJ or binary STL basename in the output directory")
    path = OUTPUT / name
    max_bytes = 16*1024**2
    if path.suffix.lower() == ".stl":
        stl_limit = 84 + _STL_RECORD.itemsize * limit
        max_bytes = stl_limit if analysis else min(max_bytes, stl_limit)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular model file up to {max_bytes} bytes")
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"Expected a regular model file up to {max_bytes} bytes")
    return path, size


def model_snapshot(path, size):
    with path.open("rb") as stream:
        raw = stream.read(size + 1)
    if len(raw) != size:
        raise ValueError("Model size changed during inspection. Retry the request.")
    return raw


def read_model(name, limit=500000, *, analysis=False):
    """Return contiguous XYZ and triangle arrays, enforcing the caller's budget early."""
    path, size = model_path(name, limit, analysis)
    if path.suffix.lower() == ".stl":
        return read_stl(model_snapshot(path, size), limit)
    with path.open("rb") as stream:
        return read_obj(stream, limit)


def read_stl(raw, limit):
    if len(raw) < 84:
        raise ValueError("Invalid binary STL header")
    count = struct.unpack_from("<I",raw,80)[0]
    if not 1 <= count <= limit:
        raise ValueError(f"Expected 1 to {limit} triangles within the file limit")
    if len(raw) != 84 + _STL_RECORD.itemsize*count:
        raise ValueError("Invalid binary STL length")
    data = np.frombuffer(raw, dtype=_STL_RECORD, offset=84)
    xyz = data["corners"].copy().reshape(-1,3)
    del data, raw
    if not np.isfinite(xyz).all() or np.max(np.abs(xyz)) > MAX_MESH_COORD:
        raise ValueError("Invalid or excessive STL coordinates")
    # Match exact triples after canonicalizing signed zero.
    xyz[xyz == 0] = 0
    keep, indices = stl_vertex_map(xyz)
    return xyz[keep].astype(np.float64), indices.reshape(-1, 3)


def _stl_candidates(xy, z):
    """Find the earliest corner in each bucket, including possible collisions."""
    n = len(z)
    bits = (n-1).bit_length()
    keys = _stl_keys(xy, z)
    # Mix the low bits of X into the high bits used as bucket addresses.
    keys *= _STL_MIX
    keys >>= 64-bits
    slots = keys.astype(np.int32)
    del keys
    table = np.full(1 << bits, n, dtype=np.int32)
    np.minimum.at(table, slots, np.arange(n, dtype=np.int32))
    return table[slots]


def _stl_first_corners(xyz):
    xy, z = _stl_words(xyz)
    first = _stl_candidates(xy, z)
    different = xy != xy[first]
    different |= z != z[first]
    if not different.any():
        return first

    # Every occurrence of a colliding position missed the same candidate.
    # Sort just those corners on both words, keeping file order within ties.
    remaining = np.flatnonzero(different).astype(np.int32)
    order = remaining[np.lexsort((xy[remaining], z[remaining]))]
    keys = xyz.view("V12").ravel()[order]
    starts = np.ones(len(order), dtype=bool)
    starts[1:] = keys[1:] != keys[:-1]
    del keys
    groups = np.cumsum(starts, dtype=np.int32)
    groups -= 1
    first[order] = order[starts][groups]
    return first


def stl_vertex_map(xyz):
    """Select first occurrences and map STL corners to their vertex indices."""
    # There are at most 1.5 million corners. Keep temporary IDs in int32
    # and assign the final vertex numbers in the original file order.
    first = _stl_first_corners(xyz)
    ids = np.arange(len(first), dtype=np.int32)
    keep = first == ids
    if keep.all():
        return slice(None), np.arange(len(first), dtype=np.int64)
    np.cumsum(keep, dtype=np.int32, out=ids)
    ids -= 1
    ids = ids[first]
    return keep, ids.astype(np.int64)


def _obj_chunks(stream):
    """Yield complete records, carrying only the unfinished line across reads."""
    pending = BytesIO()
    while chunk := stream.read(32768):
        # A CRLF pair split across reads produces a harmless empty line.
        if b"\r" in chunk:
            chunk = chunk.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        end = chunk.rfind(b"\n") + 1
        if end:
            pending.write(chunk[:end])
            yield pending.getvalue()
            pending = BytesIO()
        pending.write(chunk[end:])
    if pending.tell():
        yield pending.getvalue()


# Only batch complete runs of simple records. Bound both numeric widths
# and the number of rows the regex engine needs to keep at once.
def _obj_runs(corner, face_rows):
    def run(name, row, rows=256):
        return rb"(?P<%s>(?:%s\n){8,%d})" % (name, row, rows)

    return re.compile(rb"^(?:" + b"|".join((
        run(b"vertices", b"v" + rb" [-+.0-9eE]{1,64}"*3),
        run(b"attributes", rb"v[tn] [^\n]{0,256}"),
        run(b"triangles", b"f" + corner*3, face_rows),
        run(b"quads", b"f" + corner*4, face_rows),
    )) + rb")", re.MULTILINE)


# Six digits cover all valid position indices. Keep plain runs large and
# bound the extra regex state for optional signs and texture/normal indices.
_OBJ_RUN = _obj_runs(rb" [0-9]{1,6}", 256)
_OBJ_INDEXED_RUN = _obj_runs(rb" [+-]?[0-9]{1,6}(?:/[-+0-9/]{1,15})?", 64)
_OBJ_POSITION = re.compile(rb" ([+-]?[0-9]{1,6})")


def _obj_blocks(stream):
    for index, block in enumerate(_obj_chunks(stream)):
        if index == 0:
            block = block.removeprefix(b"\xef\xbb\xbf")
        start = 0
        indexed = b"/" in block or b"-" in block or b"+" in block
        pattern = _OBJ_INDEXED_RUN if indexed else _OBJ_RUN
        for run in pattern.finditer(block):
            if start < run.start():
                yield None, block[start:run.start()]
            if run.lastgroup != "attributes":
                yield run.lastgroup, run[0]
            start = run.end()
        if start < len(block):
            yield None, block[start:]


def _obj_records(block, coords, indices, quads, limit):
    for line in BytesIO(block):
        fields = line.partition(b"#")[0].split(None, 5)
        if not fields:
            continue
        if fields[0] == b"v":
            if len(fields) != 4 or len(coords) >= 3*_OBJ_VERTEX_LIMIT:
                raise ValueError(f"Expected XYZ coordinates and at most {_OBJ_VERTEX_LIMIT} vertices")
            x, y, z = float(fields[1]), float(fields[2]), float(fields[3])
            if not (abs(x) <= MAX_MESH_COORD and abs(y) <= MAX_MESH_COORD
                    and abs(z) <= MAX_MESH_COORD):
                raise ValueError("Invalid or excessive OBJ coordinates")
            coords.extend((x, y, z))
        elif fields[0] == b"f":
            if len(fields) not in (4, 5):
                raise ValueError("Expected triangles or convex quads")
            if len(indices)//3 + len(fields)-3 > limit:
                raise ValueError(f"Expected at most {limit} triangles")
            n = len(coords)//3
            ids = [int(field.partition(b"/")[0]) for field in fields[1:]]
            face = [i-1 if i>0 else n+i for i in ids]
            if min(face)<0 or max(face)>=n:
                raise ValueError("Invalid OBJ vertex index")
            indices.extend(face[:3])
            if len(face)==4:
                quads.append(len(indices)//3-1)
                indices.extend((face[0],face[2],face[3]))


def _quad_turns(points):
    """Check planarity and retain the direction of each corner turn."""
    edges = np.roll(points, -1, axis=1) - points
    scale = np.max(np.abs(edges), axis=(1, 2))
    scale[scale == 0] = 1
    edges /= scale[:, None, None]
    following = np.roll(edges, -1, axis=1)
    turns = np.cross(edges, following)
    squared = np.einsum("ijk,ijk->ij", turns, turns)
    # When |tan(angle)| is below 2^-20 the cross product can lose over
    # 20 bits. Short perpendicular edges do not need this fallback.
    dot = np.einsum("ijk,ijk->ij", edges, following)
    rows, corners = np.nonzero(squared <= (dot * 2.**-20)**2)
    if len(rows):
        # A power-of-two rescaling preserves the input bits and keeps
        # products measurable even on tiny faces. Bound the shift for
        # coordinates shared by all four corners far from the origin.
        shift = -np.frexp(scale[rows])[1]
        shift = np.minimum(shift, np.finfo(float).maxexp - math.frexp(MAX_MESH_COORD)[1])
        a, b, c = (np.ldexp(points[rows, (corners+i)%4], shift[:, None]) for i in range(3))
        stable = face_normals(a, b, c) / np.ldexp(scale[rows], shift)[:, None]**2
        turns[rows, corners] = stable
        squared[rows, corners] = np.einsum("ij,ij->i", stable, stable)
    planar = np.abs(np.einsum("ij,ij->i", edges[:, 0], turns[:, 1])) <= 1e-12
    # Once planarity is known, only relative turn sizes matter. Avoid
    # losing their signs when squaring very small normals.
    peak = np.max(squared, axis=1)
    tiny = peak < np.finfo(float).tiny / 1e-12
    if tiny.any():
        small = turns[tiny]
        magnitude = np.max(np.abs(small), axis=(1, 2))
        magnitude[magnitude == 0] = 1
        small /= magnitude[:, None, None]
        turns[tiny] = small
        peak[tiny] = np.max(np.einsum("ijk,ijk->ij", small, small), axis=1)
    return turns, np.sqrt(peak), planar


def read_obj(stream, limit):
    coords, indices, quads = array("d"), array("q"), array("q")
    for kind, block in _obj_blocks(stream):
        if kind == "vertices":
            # Match scalar float() rounding, including subnormals and signed zero.
            try:
                values = np.fromiter(map(float, block.replace(b"v", b" ").split()), np.float64)
            except ValueError:
                pass  # Let the line reader identify the first invalid record.
            else:
                if (len(coords) + len(values) <= 3*_OBJ_VERTEX_LIMIT
                        and np.max(np.abs(values)) <= MAX_MESH_COORD):
                    coords.frombytes(values.tobytes())
                    continue
        elif kind is not None:
            width = 4 if kind == "quads" else 3
            if b"/" in block:
                # Only the position before the first slash defines connectivity.
                ids = np.asarray(_OBJ_POSITION.findall(block), dtype=np.int64)
            else:
                ids = np.fromstring(block.replace(b"f", b" "), dtype=np.int64, sep=" ")
            ids = ids.reshape(-1, width)
            # A run cannot contain vertex declarations. Resolve all negative
            # references against the current count, keeping zero invalid.
            n = len(coords)//3
            if b"-" in block:
                np.add(ids, n+1, out=ids, where=ids < 0)
            start = len(indices)//3
            end = start + len(ids)*(width-2)
            if end <= limit and ids.min() >= 1 and ids.max() <= n:
                ids -= 1
                if width == 4:
                    quads.frombytes(np.arange(start, end, 2, dtype=np.int64).tobytes())
                    ids = np.take(ids, (0, 1, 2, 0, 2, 3), axis=1)
                indices.frombytes(ids.tobytes())
                continue
        # Handle mixed syntax and report errors in record order.
        _obj_records(block, coords, indices, quads, limit)
    if not indices:
        raise ValueError("Empty OBJ")
    vertices = np.frombuffer(coords,dtype=np.float64).reshape(-1,3)
    triangles = np.frombuffer(indices,dtype=np.int64).reshape(-1,3)
    starts = np.frombuffer(quads,dtype=np.int64)
    # A triangle fan can cover the wrong area for concave or crossed quads.
    # Check planar faces in bounded batches, retaining degenerate diagnostics.
    batch_size = 8192
    for offset in range(0,len(starts),batch_size):
        batch = starts[offset:offset+batch_size]
        ids = np.column_stack((triangles[batch],triangles[batch+1,2]))
        turns, max_turn, planar = _quad_turns(vertices[ids])
        normal = turns[:,0]+turns[:,2]
        normal_length = np.linalg.norm(normal,axis=1)
        signed_turns = np.einsum("ijk,ik->ij",turns,normal)
        tolerance = 1e-12*normal_length*max_turn
        reflex = np.any(signed_turns < -tolerance[:,None],axis=1)
        # A symmetric bow tie has zero summed normal. Both pairs of opposite
        # corners turn in opposite directions even when their areas cancel.
        opposite = np.einsum("ijk,ijk->ij",turns[:,:2],turns[:,2:])
        crossed = np.all(opposite < (-1e-12*max_turn**2)[:,None],axis=1)
        if np.any(planar & (reflex | crossed)):
            raise ValueError("Expected triangles or convex quads")
    return vertices, triangles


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
    return read_model(filename, analysis=True)


def edge_counts(triangles, vertex_count):
    # Pack direction into bit zero so a single in-place sort groups edges.
    # All callers use signed int64 indices within the mesh vertex budget.
    keys = np.empty((3,len(triangles)), dtype=np.int64)
    for i in range(3):
        a, b = triangles[:,i], triangles[:,(i+1)%3]
        row = keys[i]
        np.minimum(a, b, out=row)
        row *= vertex_count
        row += np.maximum(a, b)
        row *= 2
        row += a < b
    keys = keys.ravel()
    keys.sort()
    # Remember identical directed neighbors before dropping the direction bit.
    same_direction = keys[1:] == keys[:-1]
    keys >>= 1
    # Mark the first occurrence of each undirected edge and a final sentinel.
    # Adjacent starts mean a boundary. Otherwise the next start distinguishes
    # pairs from runs of three or more, without per-edge int64 index arrays.
    starts = np.ones(len(keys) + 1, dtype=bool)
    np.not_equal(keys[1:], keys[:-1], out=starts[1:-1])
    boundary = np.count_nonzero(starts[:-1] & starts[1:])
    shared = starts[:-2] & ~starts[1:-1]
    nonmanifold = np.count_nonzero(shared & ~starts[2:])
    winding = np.count_nonzero(shared & starts[2:] & same_direction)
    return int(boundary), int(nonmanifold), int(winding)


# Only small reports live across calls. Never retain model bytes or mesh arrays.
_INSPECTION_LIMIT = 64
_inspections = OrderedDict()
_inspection_lock = Lock()


def inspection_report(filename):
    limit = 500000
    path, size = model_path(filename, limit, analysis=True)
    # Hash and parse the same snapshot, including on filesystems with coarse mtimes.
    raw = model_snapshot(path, size)
    fmt = path.suffix.lower()
    key = (fmt, sha256(raw).digest())
    with _inspection_lock:
        cached = _inspections.get(key)
        if cached is not None:
            _inspections.move_to_end(key)
            return cached.model_copy(deep=True, update={"filename": filename})

    # Parsing and geometry work do not hold the cache lock.
    if fmt == ".stl":
        mesh = read_stl(raw, limit)
    else:
        mesh = read_obj(BytesIO(raw), limit)
    del raw
    report = inspect_mesh(filename, *mesh)
    with _inspection_lock:
        _inspections[key] = report.model_copy(deep=True)
        _inspections.move_to_end(key)
        if len(_inspections) > _INSPECTION_LIMIT:
            _inspections.popitem(last=False)
    return report


@server.tool()
def sculta_inspect(filename: str, expected_xyz: tuple[float, float, float] | None = None,
                   tolerance: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 1e-6) -> Inspection:
    """Read an OBJ or binary STL basename in the output directory without changing it.
    Measure the mesh and check edge incidence, orientation and optional XYZ extents.
    Tolerance is absolute in model units. Null volume means the solid check failed.
    """
    validate_dimensions(expected_xyz)
    return compare_dimensions(inspection_report(filename), expected_xyz, tolerance)


def validate_dimensions(expected_xyz):
    if expected_xyz is not None and not all(math.isfinite(x) and x >= 0 for x in expected_xyz):
        raise ValueError("Expected dimensions must be finite and nonnegative")


def compare_dimensions(report, expected_xyz, tolerance):
    if expected_xyz is not None:
        delta = np.asarray(report.dimensions_xyz) - expected_xyz
        report.deviation_xyz = delta.tolist()
        report.dimensions_match = bool(np.all(np.abs(delta) <= tolerance))
    return report


def referenced_bounds(points, triangles):
    # Readers already check indices. A byte per vertex replaces sorting the
    # corner indices and gathering two copies of the referenced coordinates.
    used = np.zeros(len(points), dtype=bool)
    used[triangles] = True
    unused = len(points) - np.count_nonzero(used)
    mask = used if unused else True
    lo = np.array([axis.min(where=mask, initial=np.inf) for axis in points.T])
    hi = np.array([axis.max(where=mask, initial=-np.inf) for axis in points.T])
    return lo, hi, unused


def check_triangle_areas(points, triangles):
    for normals in triangle_normals(points, triangles):
        if not np.all(np.any(normals != 0, axis=1)):
            raise ValueError("Degenerate triangles detected. Check dimensions or move closer to the origin.")


def inspect_mesh(filename, points, tri):
    lo, hi, unused = referenced_bounds(points, tri)
    size = hi - lo
    boundary, nonmanifold, winding = edge_counts(tri, len(points))
    area = 0.0
    degenerate = 0
    for normals in triangle_normals(points, tri):
        # Squaring a small nonzero cross product can underflow to zero.
        x, y, z = normals.T
        lengths = np.hypot(np.hypot(x, y), z)
        degenerate += int(np.count_nonzero(lengths == 0))
        area += float(lengths.sum()) / 2
    issues = [name for name, count in (
        ("boundary_edges", boundary), ("nonmanifold_edges", nonmanifold),
        ("winding_conflicts", winding), ("degenerate_triangles", degenerate)) if count]
    volume = None
    if not issues:
        try:
            # Keep distant coordinates out of the signed volume sum.
            origin = measurement_origin(lo, hi)
            local = points - origin if origin.any() else points
            solid = md.Manifold(md.Mesh64(local, tri.astype(np.uint64)))
            volume = check_solid(solid)
        except (ValueError, md.ManifoldError) as exc:
            # Opposite copies of one triangle can pass edge checks but fail
            # during construction. Keep measurements for these invalid solids.
            if isinstance(exc, md.ManifoldError) and exc.code != md.Error.NotManifold:
                raise
            issues.append("invalid_solid_or_nonpositive_volume")
    return Inspection(
        filename=filename, dimensions_xyz=size.tolist(), bounds_min=lo.tolist(),
        bounds_max=hi.tolist(), vertices=len(points), unused_vertices=unused,
        triangles=len(tri), surface_area=area, volume=volume, boundary_edges=boundary,
        nonmanifold_edges=nonmanifold, winding_conflicts=winding,
        degenerate_triangles=degenerate, solid_check_passed=volume is not None,
        deviation_xyz=None, dimensions_match=None, issues=issues)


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
    if step.wrap_radius is not None:
        return wrap(section,step,depth)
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


def stock(step):
    """Hull of eight rounded or clipped corners, centered like the CLI box."""
    if len(step.dimensions) != 4:
        raise ValueError("Supply [width,depth,height,edge]")
    x, y, z, edge = step.dimensions
    if not 1e-9 < edge < min(x,y,z)/2:
        raise ValueError("Edge must be positive and below half the smallest dimension")
    half = np.array([x,y,z])/2
    signs = np.array(list(product((-1,1), repeat=3)))
    if step.shape == "chamfer_box":
        points = signs[:,None,:] * (half - np.eye(3)*edge)
        return md.Manifold.hull_points(points.reshape(-1,3))
    if step.segments % 4:
        raise ValueError("Use a multiple of four segments for rounded corners")
    ball = md.Manifold.sphere(edge, step.segments)
    return md.Manifold.batch_hull([ball.translate(v) for v in signs*(half-edge)])


def wrap(section, step, depth):
    # Local X is arc length, Y becomes axial Z, positive normal points to -Y.
    radius = step.wrap_radius
    left, _, right, _ = section.bounds()
    if max(abs(left),abs(right)) >= math.pi*radius or depth >= radius:
        raise ValueError("Keep the design inside the seam and the depth below radius")
    # Extend into the stock to bridge chord gaps on a faceted cylinder.
    overlap = radius*(1-math.cos(math.pi/step.segments))*2
    low = -depth if step.op == "difference" else -overlap
    high = overlap if step.op == "difference" else depth
    if step.op == "difference" and depth <= overlap/2:
        raise ValueError("Cut too shallow for the cylinder facets. Increase segments")
    blank = section.extrude(high-low).translate((0,0,low))
    n = max(2, math.ceil((right-left)*step.segments/(math.tau*radius)))
    if blank.num_tri()*n*n > 400000:
        raise ValueError("Reduce wrap segments, lettering length or outline detail")
    def bend(points):
        angle = points[:,0]/radius
        r = radius + points[:,2]
        return np.column_stack((r*np.sin(angle), -r*np.cos(angle), points[:,1]))
    return blank.refine(n).warp_batch(bend)


def _expand_png(img, stream):
    """Resolve palette entries and color keys before interpolating heights."""
    # Pillow forces nearest-neighbor resizing for bilevel and indexed images.
    if img.mode == "P":
        # PNG transparency can live in the palette's alpha channel or in
        # info["transparency"]. Resolve either representation before resizing.
        return img.convert("RGBA" if img.has_transparency_data else "RGB")
    if img.mode == "1":
        img = img.convert("L")
    if "transparency" in img.info:
        if img.mode == "L":
            # Grayscale samples below 8 bits expand to 0..255, but Pillow
            # may leave the tRNS key in the original range. Read the IHDR
            # bit depth after decoding so the seek cannot disrupt loading.
            img.load()
            stream.seek(24)
            bits = stream.read(1)[0]
            key = img.info["transparency"]
            if bits in (1, 2, 4) and key < (1 << bits):
                img.info["transparency"] = key * 255 // ((1 << bits) - 1)
        return img.convert("RGBA")
    return img


def heightmap(step):
    """Sample a grayscale raster and close the surface with a flat back."""
    from PIL import Image, ImageOps
    name = step.filename
    if not name or Path(name).name != name or Path(name).suffix.lower() not in (".jpg",".jpeg",".png"):
        raise ValueError("Supply a PNG or JPEG basename")
    path = OUTPUT/name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16*1024**2:
        raise ValueError("Expected a local image up to 16 MiB")
    if len(step.dimensions)!=4 or min(step.dimensions)<=1e-9:
        raise ValueError("Supply positive [width,height,backing,relief]")
    width, height, backing, relief = step.dimensions
    with path.open("rb") as stream, Image.open(stream, formats=["JPEG","PNG"]) as img:
        if img.width*img.height > 16000000 or min(img.size)<2:
            raise ValueError("Use 2x2 to 16 megapixel images")
        # Pillow decodes 16-bit grayscale PNGs as I or I;16. RGBA clips
        # samples above 255, while F preserves them and supports reduction.
        gray16 = img.format == "PNG" and img.mode in ("I", "I;16")
        if gray16:
            transparent = img.info.get("transparency")
            mask = Image.fromarray(np.asarray(img) == transparent) if transparent is not None else None
            img = img.convert("F")
            if mask is not None:
                # Resolve the exact transparency key before interpolating.
                img.paste(0, mask=mask)
        elif img.format == "PNG":
            img = _expand_png(img, stream)
        img.thumbnail((step.segments,step.segments))
        if min(img.size)<2:
            raise ValueError("Increase segments or reduce image aspect ratio")
        # Respect camera orientation before mapping displayed rows onto model Y.
        oriented = ImageOps.exif_transpose(img)
        if gray16:
            # Bicubic interpolation can overshoot near a sharp step.
            gray = np.clip(np.asarray(oriented, dtype=float), 0, 65535) / 65535
        else:
            rgba = oriented.convert("RGBA")
            gray = np.asarray(rgba.convert("L"),dtype=float)*np.asarray(rgba.getchannel("A"))/65025
    rows, cols = gray.shape
    x,y = np.meshgrid(np.linspace(-width/2,width/2,cols),np.linspace(-height/2,height/2,rows))
    top = np.column_stack((x.ravel(), y.ravel(), backing+relief*gray[::-1].ravel()))
    bottom = top.copy()
    bottom[:,2] = 0
    count = rows*cols
    grid = np.arange(count).reshape(rows,cols)
    a = grid[:-1,:-1].ravel()
    faces = np.vstack((np.column_stack((a,a+1,a+cols+1)),np.column_stack((a,a+cols+1,a+cols))))
    ring = np.concatenate((grid[0,:-1],grid[:-1,-1],grid[-1,:0:-1],grid[:0:-1,0]))
    nxt = np.roll(ring,-1)
    triangles = np.vstack((faces,faces[:,::-1]+count,
                           np.column_stack((ring+count,nxt+count,nxt)),
                           np.column_stack((ring+count,nxt,ring))))
    return md.Manifold(md.Mesh64(np.vstack((top,bottom)), triangles.astype(np.uint64)))


def operand(step, primitive):
    if step.wrap_radius is not None and step.shape not in ("text","outline"):
        raise ValueError("Only text and outlines can wrap")
    if step.path and step.shape != "stroke":
        raise ValueError("Only strokes take a path")
    if step.shape not in ("model","heightmap") and step.filename is not None:
        raise ValueError("Only models and heightmaps take filenames")
    if step.shape not in ("text","outline") and (step.text is not None or step.contours):
        raise ValueError("Unexpected engraving data")
    if step.shape in ("round_box","chamfer_box"):
        solid = stock(step)
    elif step.shape == "heightmap":
        solid = heightmap(step)
        check_solid(solid)
    elif step.shape == "stroke":
        solid = stroke(step,primitive)
    elif step.shape in CUTTERS:
        solid = cutter(step,primitive)
    elif step.shape in ("text","outline"):
        solid = carving(step)
    elif step.shape == "model":
        if step.dimensions:
            raise ValueError("Use scale to resize imported models")
        solid = from_mesh(*read_model(step.filename))
        return transform_model(solid, step.rotate_deg, step.translate, step.scale)
    else:
        solid = primitive(step.shape,tuple(step.dimensions),step.segments)
    return solid.scale(step.scale).rotate(step.rotate_deg).translate(step.translate)


@lru_cache(maxsize=8)
def _unit_cylinder(segments, cli_revision):
    """Keep the CLI's ring samples and triangulation across size changes."""
    vertices, faces, _ = geometry("cylinder", 1, 2, segments)
    points, triangles = arrays(vertices, faces, limit=500000)
    points.flags.writeable = triangles.flags.writeable = False
    return points, triangles


def make_primitive(shape, dimensions, segments):
    counts = {"box":3, "cylinder":2, "cone":3, "pipe":3, "sphere":1, "torus":2}
    if len(dimensions) != counts[shape]:
        raise ValueError("Incorrect dimensions")
    # Leave invalid dimensions and radius-dependent chord tolerances to the
    # CLI. With a fixed segment count only the ring radius and Z values vary.
    if (shape == "cylinder" and isinstance(segments, int)
            and all(1e-9 < d <= MAX_MESH_COORD for d in dimensions)):
        try:
            info = CLI.stat()
        except OSError:
            pass  # Keep the normal CLI error below.
        else:
            revision = (CLI, info.st_ino, info.st_size, info.st_mtime_ns)
            points, triangles = _unit_cylinder(segments, revision)
            radius, height = dimensions
            # Scale before constructing the solid so its precision and
            # coplanar face groups reflect the requested dimensions.
            return from_mesh(points * (radius, radius, height/2), triangles)
    args = list(dimensions)
    if shape != "box":
        args.append(segments)
    if shape in ("torus","sphere"):
        args.append(max(4,segments//2))
    vertices, faces, _ = geometry(shape,*args)
    return from_mesh(*arrays(vertices,faces,limit=500000))


def from_mesh(points, triangles):
    solid = md.Manifold(md.Mesh64(points,np.asarray(triangles,dtype=np.uint64)))
    check_solid(solid)
    return solid


def solid_bounds(solid):
    return np.asarray(solid.bounding_box()).reshape(2, 3)


def _local_solid(solid):
    origin = measurement_origin(*solid_bounds(solid))
    return solid.translate((-origin).tolist()) if origin.any() else solid


def _volume_may_cancel(solid, volume):
    # One bounding-box volume ULP per triangle estimates when roundoff
    # could affect nine significant digits of the signed volume.
    x0, y0, z0, x1, y1, z1 = solid.bounding_box()
    box_volume = (x1-x0) * (y1-y0) * (z1-z0)
    return solid.num_tri() * math.ulp(box_volume) > 1e-9 * abs(volume)


def check_solid(solid):
    """Validate a solid and return its signed volume without moving the model."""
    if solid.status() != md.Error.NoError or solid.is_empty():
        raise ValueError("Expected a closed oriented solid and a nonempty result")
    count = solid.num_tri()
    if count > 500000:
        raise ValueError("Exceeded triangle budget")
    # Measure the evaluated geometry near zero, preserving coordinate rounding
    # from transforms and leaving the original solid in place for later steps.
    local = _local_solid(solid)
    volume = local.volume()
    if _volume_may_cancel(local, volume):
        # Recenter distant pieces separately, preserving the sign of cavities.
        # A single thin shell can still lose volume within a face determinant.
        volumes = []
        for part in local.decompose():
            piece = _local_solid(part)
            value = piece.volume()
            if _volume_may_cancel(piece, value):
                mesh = piece.to_mesh64()
                value = signed_volume(mesh.vert_properties[:, :3], mesh.tri_verts)
            volumes.append(value)
        volume = math.fsum(volumes)
    if not math.isfinite(volume) or volume <= 0:
        raise ValueError("Check winding or volume")
    return volume


def compose_operands(stock, tools):
    # Build arrays in world coordinates first so pitch and rotation retain
    # their meaning. Use one local frame for both the copies and the cut.
    bounds = np.asarray([s.bounding_box() for s in (stock, *tools)])
    origin = measurement_origin(bounds[:, :3].min(axis=0), bounds[:, 3:].max(axis=0))
    if origin.any():
        # Rebuild coplanar face groups locally. Otherwise a cut can retain
        # redundant edge vertices that coincide on translation back.
        shift = (-origin).tolist()
        stock = stock.translate(shift).as_original()
        tools = [s.translate(shift).as_original() for s in tools]
    tool = tools[0] if len(tools) == 1 else md.Manifold.batch_boolean(tools, md.OpType.Add)
    return stock, tool, origin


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
    round_box or chamfer_box [width,depth,height,edge] treats all edges.
    heightmap [width,height,backing,relief] uses a PNG/JPEG filename and starts at Z=0.
    For 16-bit grayscale PNGs, height above the backing is relief * gray / 65535.
    For text/outline set wrap_radius to wrap around Z at the -Y side, matching cylinder segments.
    Saves a new file. Use cutters longer than stock for through holes.
    """
    if steps[0].op != "base" or steps[0].copies != 1 or sum(s.copies for s in steps)>128:
        raise ValueError("Start with a single base and use at most 128 instances")
    if any(s.pitch is not None and (s.copies < 2 or not any(s.pitch)) for s in steps):
        raise ValueError("Linear arrays need multiple copies and nonzero pitch")
    primitive = lru_cache(maxsize=8)(make_primitive)
    result = operand(steps[0],primitive)
    volume = check_solid(result)
    for step in steps[1:]:
        if step.op == "base":
            raise ValueError("Only the first step can be base")
        part = operand(step,primitive)
        if part.num_tri()*step.copies > 1000000:
            raise ValueError("Reduce segments or copies")
        tools = [part]
        if step.copies > 1:
            tools = [part.translate(tuple(i*x for x in step.pitch)) if step.pitch
                     else part.rotate((0,0,360*i/step.copies)) for i in range(step.copies)]
        result, tool, origin = compose_operands(result, tools)
        feature = step.shape in CUTTERS or step.shape in ("text","outline","stroke")
        if feature:
            check_solid(tool)
            before = volume
            before_area = result.surface_area()
            if step.op == "union":
                separate_area = before_area + tool.surface_area()
        if step.op == "union":
            result = result + tool
        elif step.op == "difference":
            result = result - tool
        else:
            result = result ^ tool
        if origin.any():
            result = result.translate(origin.tolist())
        volume = check_solid(result)
        if feature and step.op == "union" and result.surface_area() >= separate_area*(1-1e-12):
            raise ValueError("Relief must touch the workpiece over a surface")
        # Retriangulation can perturb the volume sum by a few ULPs. A real
        # narrow hole can remove just as little material but adds wall area.
        if (feature and abs(volume - before) <= 4 * math.ulp(before)
                and math.isclose(result.surface_area(), before_area, rel_tol=1e-12)):
            raise ValueError("Feature had no effect. Check the surface position and direction")
    mesh = result.to_mesh64()
    original = mesh.vert_properties[:, :3]
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    if format == "stl":
        # Report the geometry written to disk, including float32 rounding.
        vertices = stl_points(original)
        _, volume = validate_mesh_with_volume(vertices, faces)
    else:
        # A nonzero total volume does not rule out collapsed world-space faces.
        vertices = original
        check_triangle_areas(vertices, faces)
    data = encode_mesh(format, original, faces, rounded=vertices)
    saved = save("assembly",format,vertices,faces,data)
    return PartResult(**saved.model_dump(), volume=volume)


class Binding(BaseModel, extra="forbid"):
    step: Annotated[int, Field(ge=0,lt=64)]
    field: Literal["dimensions","translate","rotate_deg","scale","pitch","wrap_radius"]
    index: Annotated[int, Field(ge=0,le=3)] = 0
    parameter: Annotated[str, Field(min_length=1,max_length=64)]
    factor: Z = 1
    offset: Z = 0

    def evaluate(self, values: dict[str, float]) -> float:
        # A rounded product can turn a zero cone radius into a negative
        # value or distort a thin wall. Round only after adding the offset.
        parameter = Fraction(str(values[self.parameter]))
        return float(Fraction(str(self.factor)) * parameter + Fraction(str(self.offset)))


class Recipe(BaseModel, extra="forbid"):
    steps: Annotated[list[Part], Field(min_length=1,max_length=64)]
    bindings: Annotated[list[Binding], Field(min_length=1,max_length=256)]
    values: dict[str,Z]


class Rebuilt(PartResult):
    recipe: str
    values: dict[str,Z]


@server.tool()
def sculta_parametric(design: Recipe | str, changes: dict[str,Z] | None = None,
                      format: Format = "obj") -> Rebuilt:
    """Build a design {steps,bindings,values} or rebuild from its returned recipe basename.
    Each zero-based binding writes factor*parameter+offset to an existing field component.
    Bindings use the decimal representations of parsed inputs and round only the final result.
    Pass changes by parameter name. Saves a fresh recipe and mesh, preserving originals.
    """
    if isinstance(design,str):
        if Path(design).name != design or not design.startswith("design-") or not design.endswith(".json"):
            raise ValueError("Use a saved design basename")
        path = OUTPUT/design
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2000000:
            raise ValueError("Invalid saved design")
        design = Recipe.model_validate_json(path.read_bytes())
    params = {b.parameter for b in design.bindings}
    if set(design.values)!=params or set(changes or {})-params:
        raise ValueError("Values must match bindings and changes must use known parameters")
    design = design.model_copy(update={"values":{**design.values,**(changes or {})}})
    rows = [s.model_dump(mode="json") for s in design.steps]
    targets = set()
    for b in design.bindings:
        target = (b.step,b.field,b.index)
        if target in targets or b.step>=len(rows):
            raise ValueError("Duplicate target or missing step")
        targets.add(target)
        value = b.evaluate(design.values)
        row = rows[b.step]
        if b.field=="wrap_radius" and b.index==0:
            row[b.field] = value
        elif isinstance(row[b.field],list) and b.index<len(row[b.field]):
            row[b.field][b.index] = value
        else:
            raise ValueError("Missing field or invalid component index")
    payload = design.model_dump_json().encode()
    if len(payload)>2000000:
        raise ValueError("Design exceeds 2 MB")
    model = sculta_compose([Part.model_validate(row) for row in rows], format)
    try:
        recipe = write_output("design","json",payload)
    except Exception:
        Path(model.path).unlink(missing_ok=True)
        raise
    return Rebuilt(**model.model_dump(),recipe=Path(recipe).name,values=design.values)


class SectionResult(BaseModel):
    path: str
    format: Literal["svg", "dxf"]
    axis: str
    offset: float
    plane_axes: str
    dimensions_uv: list[float]
    contours: int
    area: float
    perimeter: float


@server.tool()
def sculta_section(filename: str, axis: Literal["x", "y", "z"] = "z",
                   offset: Annotated[float, Field(allow_inf_nan=False)] = 0,
                   format: Literal["svg", "dxf"] = "svg") -> SectionResult:
    """Slice a closed OBJ or binary STL at an absolute axis coordinate in model units.
    Use an output-directory basename. Returns net area and perimeter including holes.
    X, Y, Z slices use YZ, ZX, XY coordinates respectively. Choose an interior plane.
    """
    points, faces = analysis_mesh(filename)
    order = {"x": (1, 2, 0), "y": (2, 0, 1), "z": (0, 1, 2)}[axis]
    # Cyclic permutations preserve winding and align the desired normal with +Z.
    points = points.take(order, axis=1)
    lo, hi, _ = referenced_bounds(points, faces)
    origin = measurement_origin(lo, hi)
    points -= origin
    solid = validate_mesh(points, faces)
    if not lo[2] < offset < hi[2]:
        raise ValueError(f"Choose an offset strictly between {lo[2]} and {hi[2]}")
    loops, origins, area = slice_mesh(solid, offset - origin[2], points[:, 2], faces)
    if not loops or not math.isfinite(area) or area <= 0:
        raise ValueError("Plane misses the solid. Choose a different offset.")
    dims, perimeter, data = section_bytes(loops, format, np.asarray(origins) + origin[:2])
    path = write_output("section-"+axis, format, data)
    return SectionResult(path=path, format=format, axis=axis, offset=offset,
                         plane_axes="".join("xyz"[i] for i in order[:2]),
                         dimensions_uv=dims, contours=len(loops), area=area, perimeter=perimeter)


class ProcessResult(ModelResult):
    original_triangles: int
    added_patch_triangles: int
    volume: float
    relative_volume_change: float | None


def validate_mesh(points, triangles):
    return validate_mesh_with_volume(points, triangles)[0]


def validate_mesh_with_volume(points, triangles):
    """Return the world-space solid and the volume used to validate it."""
    if not len(triangles) or not np.isfinite(points).all():
        raise ValueError("Invalid output mesh")
    if any(edge_counts(np.asarray(triangles, dtype=np.int64), len(points))):
        raise ValueError("Mesh must be closed and consistently oriented")
    check_triangle_areas(points, triangles)
    solid = md.Manifold(md.Mesh64(np.ascontiguousarray(points, dtype=np.float64),
                                  np.ascontiguousarray(triangles, dtype=np.uint64)))
    return solid, check_solid(solid)


def save_processed(name, fmt, p, f, original_count, patches=0, source=None, limit=None):
    # Validate the coordinates actually represented by binary STL.
    points = stl_points(p) if fmt == "stl" else p
    solid, volume = validate_mesh_with_volume(points, f)
    change = None
    if source is not None:
        original, source_volume = source
        if sorted(x.genus() for x in original.decompose()) != sorted(x.genus() for x in solid.decompose()):
            raise ValueError("Reduction changed shell topology. Increase target_triangles.")
        change = abs(volume/source_volume-1)
        if change > limit:
            raise ValueError(f"Volume change {change:.3%} exceeds {limit:.3%}. Increase target_triangles.")
    data = encode_mesh(fmt, p, f, rounded=points)
    if fmt == "obj" and len(data) > 16*1024**2:
        raise ValueError("Output exceeds the inspection limit. Choose STL or reduce triangle count.")
    result = save(name, fmt, points, f, data)
    return ProcessResult(**result.model_dump(), original_triangles=original_count,
                         added_patch_triangles=patches, volume=volume,
                         relative_volume_change=change)


@server.tool()
def sculta_repair(filename: str, fill_small_holes: bool = False, format: Format = "obj") -> ProcessResult:
    """Repair a single shell in the output folder. Weld exact positions, remove duplicate
    and zero-area triangles, fix winding. Opt in to closing triangular and quad openings.
    Save a new file only if the solid check passes. Up to 100000 input triangles."""
    p, f = read_model(filename, limit=100000)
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
    source = validate_mesh_with_volume(p, f)
    # The validated solid excludes unreferenced OBJ vertices from its bounds.
    points, faces = simplify_mesh(p, f, target_triangles, bounds=solid_bounds(source[0]))
    return save_processed("lod", format, points, faces, len(f), source=source, limit=max_volume_change)


@server.tool()
def sculta_render(filename: str, view_size: Annotated[int, Field(ge=128, le=768)] = 384,
                  inspect: bool = False, expected_xyz: tuple[float, float, float] | None = None,
                  tolerance: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 1e-6) -> CallToolResult:
    """Render a local mesh basename in front, right, top and isometric views.
    Return the PNG directly for visual inspection and save a local copy. Up to 500000 triangles.
    Set inspect=true or supply expected_xyz to include measurements and topology checks."""
    validate_dimensions(expected_xyz)
    p, f = analysis_mesh(filename)
    report = None
    if inspect or expected_xyz is not None:
        report = compare_dimensions(inspect_mesh(filename, p, f), expected_xyz, tolerance).model_dump()
    data = render_views(p, f, view_size)
    image_path = write_output("views","png",data)
    return CallToolResult(structuredContent=report, content=[
        TextContent(type="text", text=image_path),
        ImageContent(type="image", mimeType="image/png", data=base64.b64encode(data).decode("ascii")),
    ] + ([TextContent(type="text", text=json.dumps(report))] if report else []))


@server.tool()
def sculta_assemble(parts: Annotated[list[Instance], Field(min_length=2, max_length=16)],
                    explode_axis: Axis = "z",
                    explode_gap: Annotated[float, Field(gt=0, le=1e12, allow_inf_nan=False)] = 5,
                    contact_tolerance: Annotated[float, Field(ge=0, le=1e6, allow_inf_nan=False)] = 1e-6
                    ) -> CallToolResult:
    """Place named OBJ or binary STL solids from the output folder and check each pair.
    Rotate in degrees, center on an earlier mate_to or align outside its bounding face
    (+x, -x, +y, -y, +z, -z), then offset in world units. Without mate_to keep
    the rotated origin. Return a grouped OBJ, CSV bill of materials and exploded PNG.
    Contact includes gaps within tolerance. Positive intersection volume takes priority.
    Limit 100000 triangles including repeats. No moving joints or Boolean union.
    """
    placed = place(parts, lambda name: validate_mesh(*analysis_mesh(name)))
    pairs = check_pairs(placed, contact_tolerance)
    shifts = layout(placed, explode_axis, explode_gap)
    obj, points, triangles, translations = export_geometry(placed, shifts)
    png = render_views(points, triangles, 320)
    payload = {
        "instances": [dict(name=name, filename=value["item"].filename,
                           rotate_deg=value["item"].rotate_deg, translation=translations[name],
                           bounds=value["bounds"].tolist(), exploded_shift=shifts[name].tolist())
                      for name, value in placed.items()],
        "pairs": pairs,
        "contact_tolerance": contact_tolerance,
        "interferences": sum(pair["status"] == "interference" for pair in pairs),
    }
    paths = {}
    try:
        for key, ext, data in [("assembly", "obj", obj), ("bom", "csv", bill(parts)),
                               ("exploded", "png", png)]:
            paths[key] = write_output(key, ext, data)
    except Exception:
        for path in paths.values():
            Path(path).unlink(missing_ok=True)
        raise
    payload.update(paths)
    return CallToolResult(structuredContent=payload, content=[
        TextContent(type="text", text=json.dumps(payload)),
        ImageContent(type="image", mimeType="image/png", data=base64.b64encode(png).decode("ascii")),
    ])


@server.tool()
def sculta_assembly_motion(
    parts: Annotated[list[Instance], Field(min_length=2, max_length=16)],
    moving: str,
    travel: Vector = (0, 0, 0),
    rotation_deg: Vector = (0, 0, 0),
    pivot: Vector = (0, 0, 0),
    samples: Annotated[int, Field(ge=2, le=301)] = 31,
    contact_tolerance: Annotated[float, Field(ge=0, le=1e6, allow_inf_nan=False)] = 1e-6,
) -> CallToolResult:
    """Sample one named part against all fixed parts after sculta_assemble placement.
    Interpolate XYZ angles around a world pivot, then add world travel. Include both
    endpoints. CSV lists every tested pair. A PNG marks the largest pairwise overlap
    in red if found. Sampling can miss collisions between poses. Mates stay fixed.
    """
    placed = place(parts, lambda name: validate_mesh(*analysis_mesh(name)))
    report, data, png = sweep(placed, moving, travel, rotation_deg, pivot, samples, contact_tolerance)
    report["csv"] = write_output("assembly-motion", "csv", data)
    images = []
    if png is not None:
        try:
            report["png"] = write_output("assembly-overlap", "png", png)
        except Exception:
            Path(report["csv"]).unlink(missing_ok=True)
            raise
        images.append(ImageContent(type="image", mimeType="image/png",
                                   data=base64.b64encode(png).decode("ascii")))
    return CallToolResult(structuredContent=report, content=[
        TextContent(type="text", text=json.dumps(report)), *images])


def export_component(name, fmt, solid, **metadata):
    check_solid(solid)
    mesh = solid.to_mesh64()
    points = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    saved = save_processed(name, fmt, points, faces, len(faces))
    return {**saved.model_dump(include=set(ModelResult.model_fields) | {"volume"}), **metadata}


def encode_plate(solid):
    """Use the same float32-representable geometry in both exchange files."""
    volume = check_solid(solid)
    mesh = solid.to_mesh64()
    original = mesh.vert_properties[:, :3]
    try:
        points = stl_points(original)
    except ValueError as exc:
        raise ValueError("Plate vertices merge at STL/3MF precision. "
                         "Set include_models=false to export drawings without meshes.") from exc
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    _, written_volume = validate_mesh_with_volume(points, faces)
    if not math.isclose(written_volume, volume, rel_tol=1e-5):
        raise ValueError("Plate volume changed at STL precision")
    try:
        stl = encode_mesh("stl", original, faces, rounded=points)
    except _STLOrientationError as exc:
        raise ValueError("Plate triangle loses its orientation at STL/3MF precision. "
                         "Set include_models=false to export drawings without meshes.") from exc
    return {"stl":stl, "3mf":three_mf.package(points, faces)}, written_volume


planetary_motion.register(server, write_output)
slider_crank.register(server, write_output)
four_bar.register(server, write_output)
plate_drawing.register(server, write_output, encode_plate, lambda: OUTPUT)
radial_cam.register(server, write_output, export_component)


@server.tool()
def sculta_3mf(filename: str, format: Literal["3mf", "obj", "stl"] = "3mf") -> dict[str, object]:
    """Convert a closed OBJ or binary STL in millimeters to 3MF, or a single 3MF
    mesh to OBJ or binary STL in millimeters. Geometry only. Up to 100000 triangles."""
    if Path(filename).suffix.lower() == ".3mf":
        if format == "3mf":
            raise ValueError("Choose obj or stl for a 3MF input")
        path = OUTPUT / filename
        if (Path(filename).name != filename or path.is_symlink() or not path.is_file()
                or path.stat().st_size > three_mf.LIMIT):
            raise ValueError("Expected a regular 3MF basename up to 16 MiB")
        points, faces, unit = three_mf.unpack(path)
        # Check millimeter coordinates after applying the build transform.
        if not np.isfinite(points).all() or np.max(np.abs(points)) > MAX_MESH_COORD:
            raise ValueError("Invalid or excessive 3MF coordinates after conversion to millimeters")
        result = save_processed("converted", format, points, faces, len(faces))
        return dict(path=result.path, triangles=len(faces), source_unit=unit, unit="millimeter")
    if format != "3mf":
        raise ValueError("Choose 3mf for OBJ or STL inputs")
    points, faces = read_model(filename, limit=three_mf.FACES)
    validate_mesh(points, faces)
    data = three_mf.package(points, faces)
    return dict(path=write_output("converted", "3mf", data), triangles=len(faces),
                unit="millimeter", bytes=len(data))
mechanical.register(server, make_primitive, export_component)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    OUTPUT = parser.parse_args().output_dir.resolve()
    if sys.platform == "win32":
        # Load the repair dependencies before Windows stdio starts. Importing
        # trimesh during a request can block on native SciPy modules beyond BLAS.
        import trimesh
    server.run(transport="stdio")
