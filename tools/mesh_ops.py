"""Processing for Sculta's local MCP tools. Geometry is returned in source units."""
# SPDX-License-Identifier: GPL-3.0-or-later
import io
import math
import numpy as np
from PIL import Image, ImageDraw

_FACE_BATCH = 8192
_PIXEL_BATCH = 65536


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


def _scaled_integers(values):
    # Binary floating-point denominators are powers of two. The largest
    # denominator is a common scale, even for widely separated coordinates.
    ratios = [float(x).as_integer_ratio() for x in values]
    scale = max(q for _, q in ratios)
    return [p*(scale//q) for p, q in ratios], scale


def face_normals(a, b, c):
    """Compute unnormalized normals without losing thin triangles to cancellation."""
    u, v = (b-a).T, (c-a).T
    normals = np.empty((len(a), 3), dtype=np.float64)
    axes = ((0, 1, 2), (1, 2, 0), (2, 0, 1))
    left = [u[j]*v[k] for _, j, k in axes]
    for i, j, k in axes:
        np.subtract(left[i], u[k]*v[j], out=normals[:, i])

    # Losing 20 bits leaves about ten decimal digits. Compare against
    # the whole normal so a zero component on a broad face stays cheap.
    nx, ny, nz = normals.T
    ratio = 2.**20
    limit = np.maximum(np.maximum(np.abs(nx), np.abs(ny)), np.abs(nz))*ratio
    for i, j, k in axes:
        rows = np.flatnonzero(np.abs(left[i]) > limit)
        if not len(rows):
            continue
        # Subtracting a distant first corner can round two edges together.
        # Use (b-a) x (c-b) instead, then resolve any remaining cancellation
        # with the original coordinates before rounding the determinant.
        p = u[j][rows]*(c[rows, k]-b[rows, k])
        q = u[k][rows]*(c[rows, j]-b[rows, j])
        det = p-q
        normals[rows, i] = det
        for row in rows[np.abs(det)*ratio < np.abs(p)]:
            (x, y, x1, y1, x2, y2), scale = _scaled_integers((
                a[row, j], a[row, k], b[row, j], b[row, k], c[row, j], c[row, k]))
            normals[row, i] = ((x1-x)*(y2-y) - (y1-y)*(x2-x)) / (scale*scale)
    return normals


def triangle_normals(points, triangles):
    """Yield unnormalized face normals in bounded batches, preserving face order."""
    for start in range(0, len(triangles), 32768):
        chunk = triangles[start:start+32768]
        a, b, c = (points[chunk[:, i]] for i in range(3))
        yield face_normals(a, b, c)


def _row_groups(rows):
    """Return stable lexicographic order and the start of each distinct row."""
    # Sort numeric columns directly instead of comparing structured records.
    # Numeric equality groups opposite signs of zero. Stable order preserves
    # the first referenced copy's sign without rounding nearby positions.
    order = np.lexsort(rows.T[::-1])
    starts = np.zeros(len(order), dtype=bool)
    starts[:1] = True
    for column in rows.T:
        values = column[order]
        starts[1:] |= values[1:] != values[:-1]
    return order, starts


def _weld_positions(points, triangles):
    # An OBJ can contain many vertices outside the shell being repaired.
    used = np.zeros(len(points), dtype=bool)
    used[triangles] = True
    all_used = used.all()
    order, starts = _row_groups(points if all_used else points[used])
    if not all_used:
        order = np.flatnonzero(used)[order]
    inverse = np.empty(len(points), dtype=np.int64)
    inverse[order] = np.cumsum(starts, dtype=np.int64) - 1
    return points[order[starts]], inverse[triangles]


def _clean_faces(points, faces):
    keep = np.empty(len(faces), dtype=bool)
    start = 0
    for normals in triangle_normals(points, faces):
        keep[start:start+len(normals)] = np.any(normals != 0, axis=1)
        start += len(normals)
    if not keep.any():
        raise ValueError("No nondegenerate triangles remain")
    if not keep.all():
        faces = faces[keep]
    # Compare unordered triples, retaining the first face's winding and the
    # original order of the surviving faces.
    order, starts = _row_groups(np.sort(faces, axis=1))
    return faces if starts.all() else faces[np.sort(order[starts])]


def _fix_closed_winding(mesh):
    """Orient neighboring faces together, leaving the global sign to the volume check."""
    from trimesh.graph import connected_component_labels
    from trimesh.grouping import group_rows

    # A closed mesh has two occurrences of each edge. If their starting
    # vertices match, exactly one of the incident faces must be reversed.
    pairs = group_rows(mesh.edges_sorted, require_count=2)
    starts = mesh.edges[:, 0]
    same = starts[pairs[:, 0]] == starts[pairs[:, 1]]

    # Represent face i by two nodes, 2*i unchanged and 2*i+1 reversed.
    # Join compatible choices across each edge, then their complements.
    links = np.empty((2*len(pairs), 2), dtype=np.int64)
    links[::2] = 2 * mesh.edges_face[pairs]
    links[::2, 1] += same
    links[1::2] = links[::2] ^ 1
    del pairs, same  # Release edge groups before building the sparse graph.
    labels = connected_component_labels(links, node_count=2*len(mesh.faces)).reshape(-1, 2)
    if np.any(labels[:, 0] == labels[:, 1]):
        # A contradictory cycle makes the shell non-orientable. Leave it
        # inconsistent so the caller rejects it in the usual winding check.
        return

    # Each shell has two complementary components. Choose one consistently.
    flip = labels[:, 0] > labels[:, 1]
    faces = np.asarray(mesh.faces).copy()
    faces[flip] = faces[flip, ::-1]
    mesh.faces = faces


def _exact_volume(points, faces):
    """Accumulate signed tetrahedron determinants before rounding once."""
    total, scale = 0, 1
    for start in range(0, len(faces), _FACE_BATCH):
        corners = points[faces[start:start+_FACE_BATCH]].reshape(-1, 9)
        for row in corners.tolist():
            (x, y, z, a, b, c, p, q, r), d = _scaled_integers(row)
            if d > scale:
                total *= (d//scale)**3
                scale = d
            det = x*(b*r-c*q) + y*(c*p-a*r) + z*(a*q-b*p)
            total += det*(scale//d)**3
    return total / (6*scale**3)


def signed_volume(points, faces, origin=None):
    """Measure a closed shell, retrying severe cancellation with integer arithmetic."""
    partials = []
    magnitude = 0.
    for start in range(0, len(faces), _FACE_BATCH):
        a, b, c = points[faces[start:start+_FACE_BATCH]].transpose(1, 0, 2)
        u, v = b-a, c-a
        if origin is not None:
            a = a-origin
        terms = np.einsum("ij,ij->i", a, np.cross(u, v))
        partials.append(math.fsum(terms.tolist()))
        # Bound the six absolute products in a dot (u cross v) using
        # 2|xy| <= x²+y². Small faces on a large thin shell need not
        # pay for an exact sum just because the bounding box is large.
        edge_squares = np.einsum("ij,ij->", u, u) + np.einsum("ij,ij->", v, v)
        magnitude += np.abs(a).max() * edge_squares
    total = math.fsum(partials)
    if abs(total)*1e-9 > 16*math.ulp(1.)*magnitude:
        return total / 6
    return _exact_volume(points, faces)


def repair_mesh(points, triangles, fill):
    import trimesh

    # Merge exact positions only. A tolerance could close designed clearances.
    unique, faces = _weld_positions(points, triangles)
    mesh = trimesh.Trimesh(unique, _clean_faces(unique, faces), process=False)
    del unique, faces
    mesh.remove_unreferenced_vertices()
    before = len(mesh.faces)
    if mesh.is_watertight:
        if not mesh.is_winding_consistent:
            _fix_closed_winding(mesh)
    elif fill:
        # Preserve the boundary traversal and triangulation used for holes.
        trimesh.repair.fix_winding(mesh)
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
    origin = measurement_origin(*mesh.bounds)
    if signed_volume(np.asarray(mesh.vertices), np.asarray(mesh.faces), origin) < 0:
        mesh.invert()
    return np.asarray(mesh.vertices), np.asarray(mesh.faces), len(mesh.faces)-before


def simplify_mesh(points, triangles, target, *, bounds):
    import fast_simplification
    if not 4 <= target < len(triangles):
        raise ValueError("Choose a triangle target between 4 and the original count minus one")
    lo, hi = bounds
    origin = measurement_origin(lo, hi)
    # The simplifier uses absolute thresholds for squared plane errors.
    # Bring the typical target edge length (span / sqrt(target)) near one.
    # A power of two preserves the bits of vertices that survive unchanged.
    _, exponent = math.frexp(math.sqrt(target) / max(hi - lo))
    scale = math.ldexp(1., exponent)
    shifted = any(origin)
    local = points - origin if shifted else points.copy()
    local *= scale
    p, f = fast_simplification.simplify(local, triangles.astype(np.int32), target_count=target)
    if len(f) >= len(triangles) or len(f) < 4:
        raise ValueError("No usable reduction. Try a higher target.")
    p /= scale
    if shifted:
        p += origin
    return p, f


def _scan_offsets(screen, mins, widths):
    """Find the left edge of a narrow strip parallel to the longest Y span."""
    # A shortened scan includes at least one pixel plus two for rounding.
    if widths.max() < 3:
        return None
    # Recover the right edge just for this batch instead of storing another
    # per-face array for the whole mesh.
    a, b, c = screen[:, :, 0].T
    right = np.maximum(np.maximum(a, b), c)
    limits = np.floor(right).astype(np.int32) + 1 - mins[:, 0] - widths
    ids = np.flatnonzero(limits)
    if not len(ids):
        return None
    xy = screen[ids, :, :2]
    x, y = xy.transpose(2, 0, 1)
    rows = np.arange(len(ids))
    dx, dy = (xy[rows, y.argmax(axis=1)] - xy[rows, y.argmin(axis=1)]).T
    slope = dx/dy
    # At the first pixel row, the leftmost of the three parallel lines
    # through the corners bounds the entire triangle from the left.
    left = np.min(x - (y-mins[ids, 1, None])*slope[:, None], axis=1)
    offsets = np.zeros((2, len(screen)))
    offsets[:, ids] = left-mins[ids, 0], slope
    return offsets, limits


def rasterize(screen, colors, mins, ranges, depth, pixels):
    """Visit nondegenerate projections in face order with bounded scratch arrays."""
    a, b, c = screen.transpose(1, 0, 2)
    ax, ay, az = a.T
    bx, by, bz = (b-a).T
    cx, cy, cz = (c-a).T
    det = bx*cy-by*cx
    scan = _scan_offsets(screen, mins, ranges[:, 0])
    counts = ranges[:, 0]*ranges[:, 1]
    # The whole view has already passed the 80-million-pixel budget.
    ends = np.cumsum(counts, dtype=np.int32)
    starts = ends - counts
    zbuf = depth.ravel()
    rgb = pixels.reshape(-1, 3)
    total = int(ends[-1])
    for start in range(0, total, _PIXEL_BATCH):
        index = np.arange(start, min(start+_PIXEL_BATCH, total), dtype=np.int32)
        # Expand small faces directly when all their pixels fit in one batch.
        if total <= _PIXEL_BATCH:
            face = np.repeat(np.arange(len(counts)), counts)
        else:
            face = np.searchsorted(ends, index, side="right")
        width = ranges[face, 0]
        local = index - starts[face]
        col = mins[face, 0] + local % width
        row = local // width
        if scan is not None:
            offsets, limits = scan
            shift = (offsets[0, face] + offsets[1, face]*row).astype(np.int32)
            col += np.clip(shift, 0, limits[face])
        row += mins[face, 1]
        x, y = col-ax[face], row-ay[face]
        denom = det[face]
        u = (x*cy[face]-y*cx[face])/denom
        v = (y*bx[face]-x*by[face])/denom
        z = az[face]+u*bz[face]+v*cz[face]
        ids = row*depth.shape[1]+col
        mask = (u >= -1e-9) & (v >= -1e-9) & (u+v <= 1+1e-9) & (z > zbuf[ids])
        ids, z, face = ids[mask], z[mask], face[mask]
        np.maximum.at(zbuf, ids, z)
        # Equal depths keep the first submitted triangle, including across batches.
        winners = zbuf[ids] == z
        dest, first = np.unique(ids[winners], return_index=True)
        rgb[dest] = colors[face[winners][first]]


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
    vx, vy = vertices[:, :2].T
    for start in range(0, len(triangles), _FACE_BATCH):
        batch = slice(start, start + _FACE_BATCH)
        i, j, k = triangles[batch].T
        ax, bx, cx = vx[i], vx[j], vx[k]
        ay, by, cy = vy[i], vy[j], vy[k]
        for axis, (a, b, c) in enumerate(((ax, bx, cx), (ay, by, cy))):
            lo = np.ceil(np.minimum(np.minimum(a, b), c))
            hi = np.floor(np.maximum(np.maximum(a, b), c))
            mins[batch, axis] = lo
            ranges[batch, axis] = hi - lo + 1
        # An edge-on face can span a large diagonal box but cover no pixels.
        # Apply the rasterizer's projected area cutoff before counting work.
        area2 = np.abs((bx-ax)*(cy-ay) - (by-ay)*(cx-ax))
        width, height = ranges[batch].T
        width *= area2 >= 1e-10
        if width.max() < 8:
            continue
        # A strip parallel to the edge spanning Y needs horizontal width
        # area2 / Y span. The pixel rows span at most the true height.
        # Pad both ends for rounding and only slide if it saves half the work.
        narrow = (width >= 8) & (height >= 2) & (area2 <= (width//2-2)*(height-1))
        if narrow.any():
            width[narrow] = np.ceil(area2[narrow]/(height[narrow]-1)) + 2
    counts = ranges[:, 0] * ranges[:, 1]
    if counts.sum(dtype=np.int64) > 80000000:
        raise ValueError("Excessive overlap. Reduce view_size or simplify first.")
    return mins, ranges, np.flatnonzero(counts)


def _render_panel(xyz, triangles, normals, basis, size):
    vertices = xyz @ basis
    for axis, scale in enumerate((size*.43, -size*.43)):
        vertices[:, axis] *= scale
        vertices[:, axis] += size*.5
    mins, ranges, active = _pixel_bounds(vertices, triangles)
    pixels = np.full((size, size, 3), [15, 34, 46], dtype=np.uint8)
    depth = np.full((size, size), -np.inf)
    # Keep the remaining faces in submission order and share the depth buffer.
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
