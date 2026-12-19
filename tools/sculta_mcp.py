"""Local Sculta tools for MCP clients. Keep stdout reserved for stdio."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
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


def generate(shape, fmt, *args):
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
    triangles = sum(len(f)-2 for f in faces)
    dimensions = [max(axis)-min(axis) for axis in zip(*vertices)]
    data = result.stdout if fmt == "obj" else binary_stl(vertices, faces, triangles)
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    OUTPUT = parser.parse_args().output_dir.resolve()
    server.run(transport="stdio")
