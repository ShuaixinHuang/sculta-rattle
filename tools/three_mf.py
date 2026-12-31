"""Single-solid 3MF Core interchange for Sculta MCP."""
# SPDX-License-Identifier: GPL-3.0-or-later
from array import array
from io import BytesIO
from string import ascii_lowercase, ascii_uppercase
from time import localtime
from xml.etree.ElementTree import TreeBuilder
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from defusedxml.ElementTree import XMLParser, parse

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
MODEL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
UNITS = {"micron": .001, "millimeter": 1., "centimeter": 10.,
         "inch": 25.4, "foot": 304.8, "meter": 1000.}
LIMIT = 16 * 1024**2
FACES = 100000
_ASCII_LOWER = str.maketrans(ascii_uppercase, ascii_lowercase)


def _compact(points, faces):
    """Drop unused positions by index, preserving vertex order and coincident vertices."""
    used = np.zeros(len(points), dtype=bool)
    used[faces] = True
    if used.all():
        return points, faces
    indices = np.cumsum(used, dtype=np.int64)
    indices -= 1
    return points[used], indices[faces]


def _model_chunks(points, faces):
    """Keep Python row lists and formatted XML local to one batch."""
    yield (f'<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}">'
           '<resources><object id="1" type="model"><mesh><vertices>')
    batch = 512
    for start in range(0, len(points), batch):
        yield ''.join(f'<vertex x="{x!s}" y="{y!s}" z="{z!s}"/>'
                      for x, y, z in points[start:start+batch].tolist())
    yield '</vertices><triangles>'
    for start in range(0, len(faces), batch):
        yield ''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>'
                      for a, b, c in faces[start:start+batch].tolist())
    yield '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>'


def package(points, faces):
    # OBJ may have more than 3*FACES vertices even for a small closed mesh.
    points, faces = _compact(points, faces)
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
            '</Types>')
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{REL}">'
            f'<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="{MODEL}"/></Relationships>')
        entry = ZipInfo("3D/3dmodel.model", localtime()[:6])
        entry.compress_type = archive.compression
        with archive.open(entry, "w") as model:
            size = 0
            for chunk in _model_chunks(points, faces):
                encoded = chunk.encode("ascii")
                size += len(encoded)
                if size > LIMIT:
                    raise ValueError("Reduce mesh size for 3MF export")
                model.write(encoded)
    return data.getvalue()


class _ModelBuilder:
    """Keep the model structure through the mesh tables, but stream their rows."""

    _mesh = [f"{{{CORE}}}{tag}" for tag in ("model", "resources", "object", "mesh")]
    _vertex = _mesh + [f"{{{CORE}}}vertices", f"{{{CORE}}}vertex"]
    _triangle = _mesh + [f"{{{CORE}}}triangles", f"{{{CORE}}}triangle"]

    def __init__(self):
        self.tree = TreeBuilder()
        self.path = []
        self.coords = array("d")
        self.indices = array("q")

    def start(self, tag, attrs):
        self.path.append(tag)
        # Match direct Core children only. Extension data may contain the
        # same tag names, including nested Core elements.
        if self.path == self._vertex:
            if len(self.coords) // 3 >= 3*FACES:
                raise ValueError("Too many 3MF vertices")
            self.coords.extend((float(attrs["x"]), float(attrs["y"]), float(attrs["z"])))
        elif self.path == self._triangle:
            if len(self.indices) // 3 >= FACES:
                raise ValueError("Too many 3MF triangles")
            self.indices.extend((int(attrs["v1"]), int(attrs["v2"]), int(attrs["v3"])))
        elif len(self.path) < len(self._vertex):
            self.tree.start(tag, attrs)

    def end(self, tag):
        if len(self.path) < len(self._vertex):
            self.tree.end(tag)
        self.path.pop()

    def close(self):
        return self.tree.close()


def read_part(archive, name, limit, target=None):
    # OPC part names ignore ASCII case. getinfo() hides duplicate ZIP entries.
    key = name.translate(_ASCII_LOWER)
    info = None
    for entry in archive.infolist():
        if entry.orig_filename.translate(_ASCII_LOWER) != key:
            continue
        if info is not None:
            raise ValueError(f"Ambiguous 3MF part: {name!r}")
        info = entry
    if info is None:
        raise ValueError(f"Missing 3MF part: {name!r}")
    if info.file_size > limit:
        raise ValueError("3MF part too large")
    with archive.open(info) as stream:
        parser = XMLParser(target=target, forbid_dtd=True)
        return parse(stream, parser=parser).getroot()


def unpack(path):
    with ZipFile(path) as archive:
        rels = read_part(archive, "_rels/.rels", 65536)
        links = [r for r in rels.findall(f"{{{REL}}}Relationship") if r.get("Type") == MODEL]
        if len(links) != 1 or links[0].get("TargetMode", "Internal") != "Internal":
            raise ValueError("Expected one internal 3MF model")
        model = _ModelBuilder()
        root = read_part(archive, links[0].attrib["Target"].lstrip("/"), LIMIT, model)
    ns = {"": CORE}
    if root.tag != f"{{{CORE}}}model" or root.get("requiredextensions"):
        raise ValueError("Expected a 3MF Core model without required extensions")
    items = root.findall("build/item", ns)
    objects = root.findall("resources/object", ns)
    if len(items) != 1 or len(objects) != 1 or items[0].attrib["objectid"] != objects[0].attrib["id"]:
        raise ValueError("Use a single 3MF object and build item")
    obj = objects[0]
    meshes = obj.findall("mesh", ns)
    if (obj.get("type", "model") != "model" or len(meshes) != 1
            or obj.find("components", ns) is not None):
        raise ValueError("Expected one direct mesh without components")
    # Vertex indices belong to a single mesh. Flattening several tables can
    # silently redirect triangles to vertices from another part of the file.
    vertex_tables = meshes[0].findall("vertices", ns)
    triangle_tables = meshes[0].findall("triangles", ns)
    if len(vertex_tables) != 1 or len(triangle_tables) != 1:
        raise ValueError("Expected one vertex table and one triangle table")
    if not model.coords or not model.indices:
        raise ValueError("Expected a non-empty 3MF mesh")
    p = np.frombuffer(model.coords, dtype=np.float64).reshape(-1, 3)
    f = np.frombuffer(model.indices, dtype=np.int64).reshape(-1, 3)
    del model  # The views own the buffers until compaction or transformation.
    if f.min() < 0 or f.max() >= len(p):
        raise ValueError("Invalid 3MF vertex index")
    p, f = _compact(p, f)
    unit = root.get("unit", "millimeter")
    if unit not in UNITS:
        raise ValueError("Unsupported 3MF unit")
    if "transform" in items[0].attrib:
        m = np.array([float(x) for x in items[0].attrib["transform"].split()]).reshape(4,3)
        if not np.isfinite(m).all() or np.linalg.det(m[:3]) == 0:
            raise ValueError("Invalid 3MF transform")
        p = p @ m[:3] + m[3]
        if np.linalg.det(m[:3]) < 0:
            f = f[:, [0,2,1]]
    if unit != "millimeter":
        p *= UNITS[unit]
    return p, f, unit
