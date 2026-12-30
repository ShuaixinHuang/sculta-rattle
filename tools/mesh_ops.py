"""Processing for Sculta's local MCP tools. All geometry stays in source units."""
# SPDX-License-Identifier: GPL-3.0-or-later
import io
import math
import numpy as np
from PIL import Image, ImageDraw


def arrays(vertices, faces, limit=100000):
    if not faces or sum(len(f)-2 for f in faces) > limit:
        raise ValueError(f"Expected 1 to {limit} triangles")
    points = np.asarray(vertices, dtype=np.float64)
    if not np.isfinite(points).all() or np.max(np.abs(points)) > 1e15:
        raise ValueError("Invalid or excessive coordinates")
    triangles = np.asarray([(f[0], f[i], f[i+1]) for f in faces
                            for i in range(1, len(f)-1)], dtype=np.int64)
    return points, triangles


def write_obj_mesh(stream, points, triangles):
    """Append OBJ records to a binary stream using zero-based global indices."""
    # Keep Python numbers, row lists and formatted text local to a batch.
    # Convert to Python scalars before formatting to preserve float precision.
    batch = 512
    for start in range(0, len(points), batch):
        lines = [f"v {x!s} {y!s} {z!s}\n" for x, y, z in points[start:start+batch].tolist()]
        stream.write("".join(lines).encode("ascii"))
    for start in range(0, len(triangles), batch):
        lines = [f"f {a+1} {b+1} {c+1}\n" for a, b, c in triangles[start:start+batch].tolist()]
        stream.write("".join(lines).encode("ascii"))


def measurement_origin(lo, hi):
    # Subtracting the nearer endpoint is exact when the interval is no
    # wider than its distance from zero. Leave axes near zero untouched.
    nearest = np.clip(0., lo, hi)
    return np.where(np.abs(nearest) >= hi - lo, nearest, 0.)


def repair_mesh(points, triangles, fill):
    import trimesh

    # Merge exact positions only. A tolerance could close designed clearances.
    unique, inv = np.unique(points, axis=0, return_inverse=True)
    faces = inv.reshape(-1)[triangles]
    a, b, c = unique[faces].transpose(1, 0, 2)
    keep = np.any(np.cross(b-a, c-a) != 0, axis=1)
    faces = faces[keep]
    if not len(faces):
        raise ValueError("No nondegenerate triangles remain")
    _, ids = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    mesh = trimesh.Trimesh(unique, faces[np.sort(ids)], process=False)
    mesh.remove_unreferenced_vertices()
    trimesh.repair.fix_winding(mesh)
    before = len(mesh.faces)
    if fill and not mesh.is_watertight:
        trimesh.repair.fill_holes(mesh)
        trimesh.repair.fix_winding(mesh)
    if not mesh.is_watertight or not mesh.is_winding_consistent:
        raise ValueError("Open or nonmanifold mesh. Only small triangular or quad holes can be filled.")
    # Welding can join separate shells at a vertex. Check connectivity across
    # edges before using the total volume to orient the whole mesh.
    labels = trimesh.graph.connected_component_labels(
        mesh.face_adjacency, node_count=len(mesh.faces))
    if np.any(labels != labels[0]):
        raise ValueError("Repair one connected shell at a time to preserve internal cavities. "
                         "Shells touching only at a vertex are separate.")
    # Each dot product is six times a signed tetrahedron volume. A common
    # origin near the shell keeps large translations out of the sum.
    origin = measurement_origin(*mesh.bounds)
    offsets = mesh.triangles[:, 0] - origin
    if math.fsum(np.einsum("ij,ij->i", offsets, mesh.triangles_cross)) < 0:
        mesh.invert()
    return np.asarray(mesh.vertices), np.asarray(mesh.faces), len(mesh.faces)-before


def simplify_mesh(points, triangles, target, *, origin=(0., 0., 0.)):
    import fast_simplification
    if not 4 <= target < len(triangles):
        raise ValueError("Choose a triangle target between 4 and the original count minus one")
    # Keep large translations out of the squared plane errors. Subtraction
    # also provides the private working copy needed by the simplifier.
    shifted = any(origin)
    local = points - origin if shifted else points.copy()
    p, f = fast_simplification.simplify(local, triangles.astype(np.int32), target_count=target)
    if len(f) >= len(triangles) or len(f) < 4:
        raise ValueError("No usable reduction. Try a higher target.")
    if shifted:
        p += origin
    return p, f


def rasterize(screen, colors, mins, ranges, depth, pixels):
    """Visit candidate pixels in face order with bounded scratch arrays."""
    ends = np.cumsum(ranges[:, 0]*ranges[:, 1], dtype=np.int64)
    zbuf = depth.ravel()
    rgb = pixels.reshape(-1, 3)
    for start in range(0, int(ends[-1]), 65536):
        index = np.arange(start, min(start+65536, ends[-1]))
        face = np.searchsorted(ends, index, side="right")
        width, height = ranges[face].T
        local = index - ends[face] + width*height
        col = mins[face, 0] + local % width
        row = mins[face, 1] + local // width
        a, b, c = screen[face].transpose(1, 0, 2)
        bx, by, bz = (b-a).T
        cx, cy, cz = (c-a).T
        det = bx*cy-by*cx
        valid = np.abs(det) >= 1e-10
        det[~valid] = 1
        x, y = col-a[:, 0], row-a[:, 1]
        u, v = (x*cy-y*cx)/det, (y*bx-x*by)/det
        z = a[:, 2]+u*bz+v*cz
        ids = row*depth.shape[1]+col
        mask = valid & (u >= -1e-9) & (v >= -1e-9) & (u+v <= 1+1e-9) & (z > zbuf[ids])
        ids, z, face = ids[mask], z[mask], face[mask]
        np.maximum.at(zbuf, ids, z)
        # Equal depths keep the first submitted triangle, including across batches.
        winners = zbuf[ids] == z
        dest, first = np.unique(ids[winners], return_index=True)
        rgb[dest] = colors[face[winners][first]]


_FACE_BATCH = 8192


def _view_normals(xyz, triangles):
    normals = np.empty((len(triangles), 3), dtype=np.float64)
    has_area = False
    for start in range(0, len(triangles), _FACE_BATCH):
        batch = slice(start, start + _FACE_BATCH)
        a, b, c = xyz[triangles[batch]].transpose(1, 0, 2)
        normal = np.cross(b-a, c-a)
        norm = np.linalg.norm(normal, axis=1)
        has_area |= np.any(norm)
        normals[batch] = normal / np.where(norm > 0, norm, 1)[:, None]
    if not has_area:
        raise ValueError("No nondegenerate triangles")
    return normals


def _pixel_bounds(vertices, triangles):
    # Check the entire view's overlap budget before rasterizing any pixels.
    mins = np.empty((len(triangles), 2), dtype=np.int32)
    ranges = np.empty_like(mins)
    for start in range(0, len(triangles), _FACE_BATCH):
        batch = slice(start, start + _FACE_BATCH)
        for axis in (0, 1):
            a, b, c = vertices[triangles[batch], axis].T
            mins[batch, axis] = np.ceil(np.minimum(np.minimum(a, b), c))
            hi = np.floor(np.maximum(np.maximum(a, b), c))
            ranges[batch, axis] = hi - mins[batch, axis] + 1
    counts = ranges[:, 0] * ranges[:, 1]
    if counts.sum(dtype=np.int64) > 80000000:
        raise ValueError("Excessive overlap. Reduce view_size or simplify first.")
    return mins, ranges, np.flatnonzero(counts)


def _render_panel(xyz, triangles, normals, basis, size):
    vertices = xyz @ basis
    vertices[:, 0] *= size*.43
    vertices[:, 1] *= -size*.43
    vertices[:, :2] += size*.5
    mins, ranges, active = _pixel_bounds(vertices, triangles)
    pixels = np.full((size, size, 3), [15, 34, 46], dtype=np.uint8)
    depth = np.full((size, size), -np.inf)
    # Skip faces whose bounding boxes contain no pixel centers. Keep the
    # remaining faces in submission order and share the depth buffer.
    for start in range(0, len(active), _FACE_BATCH):
        ids = active[start:start+_FACE_BATCH]
        light = np.abs((normals[ids] @ basis) @ np.array([-.36, .48, .8]))
        colors = ((.28+.72*light[:, None])*[89, 228, 200]).astype(np.uint8)
        rasterize(vertices[triangles[ids]], colors, mins[ids], ranges[ids], depth, pixels)
    return Image.fromarray(pixels)


def render_views(points, triangles, size):
    """Four orthographic views with a per-pixel depth buffer."""
    # Project each referenced vertex once per view. Boolean indexing gives
    # us a private copy for normalization even when the input is read-only.
    used = np.zeros(len(points), dtype=bool)
    used[triangles] = True
    xyz = points[used].astype(np.float64, copy=False)
    if not used.all():
        triangles = (np.cumsum(used, dtype=np.int64) - 1)[triangles]
    lo = np.array([axis.min() for axis in xyz.T])
    hi = np.array([axis.max() for axis in xyz.T])
    span = hi - lo
    scale = span.max()
    if not scale:
        raise ValueError("No visible geometry")
    # A world-space midpoint can round to an endpoint. Center locally.
    xyz -= lo
    if scale < np.sqrt(np.finfo(np.float64).tiny):
        # Avoid underflow when squaring tiny spans for the radius.
        xyz /= scale
        span /= scale
    xyz -= span * 0.5
    xyz /= np.linalg.norm(span) * 0.5
    normals = _view_normals(xyz, triangles)
    result = Image.new("RGB", (2*size, 2*size), "#0b1921")
    views = [("FRONT", (0,-1,0), (0,0,1)), ("RIGHT", (1,0,0), (0,0,1)),
             ("TOP", (0,0,1), (0,1,0)), ("ISO", (1,-1,1), (0,0,1))]
    for j, (name, eye, up) in enumerate(views):
        eye = np.array(eye)/np.linalg.norm(eye)
        right = np.cross(up, eye)
        right /= np.linalg.norm(right)
        basis = np.column_stack((right, np.cross(eye, right), eye))
        panel = _render_panel(xyz, triangles, normals, basis, size)
        draw = ImageDraw.Draw(panel)
        draw.text((9, 7), name, fill="#d2e6ef")
        draw.rectangle((0, 0, size-1, size-1), outline="#284251")
        result.paste(panel, (size*(j%2), size*(j//2)))
    buffer = io.BytesIO()
    result.save(buffer, format="PNG")
    return buffer.getvalue()
