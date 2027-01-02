"""Exercise inspection reuse without building the CLI."""
# SPDX-License-Identifier: GPL-3.0-or-later
from collections import defaultdict
from io import BytesIO
from itertools import product
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from defusedxml.common import DTDForbidden
from PIL import Image

from preview_bench import diagonal_box, slanted_box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mesh_ops
import sculta_mcp as mcp
import three_mf


def triangle(width):
    return f"v 0 0 0\nv {width} 0 0\nv 0 1 0\nf 1 2 3\n".encode()


class PNGHeightmapTest(unittest.TestCase):
    def test_alpha_in_palette_without_transparency_key(self):
        # Pillow 13.1 decodes a PNG with fractional tRNS entries this way.
        # Build the decoded image directly to cover older Pillow versions too.
        indices = bytes([0, 1, 2, 2, 0, 1])
        colors = [(12,34,56,0), (255,255,255,128), (22,33,44,255)]
        image = Image.frombytes("P", (3, 2), indices)
        image.putpalette(b"".join(map(bytes, colors)), rawmode="RGBA")
        self.assertNotIn("transparency", image.info)
        expanded = mcp._expand_png(image, BytesIO())
        self.assertEqual(expanded.mode, "RGBA")
        self.assertEqual(expanded.tobytes(), b"".join(bytes(colors[i]) for i in indices))


class OBJImportTest(unittest.TestCase):
    def test_mixed_batches_preserve_indices_and_float_bits(self):
        # Group, comment, slash and relative-index records can interrupt a
        # run. Resolve negative indices before reading the next vertices.
        square = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"
        sample = b"v -0.0 5e-324 1.0000000000000002\n"
        raw = (b"\xef\xbb\xbf" + square*3 + b"f 1 2 3\n"*17 +
               b"g wall\nf -4/1 -3/2 -2/3 -1/4 # relative\n" + sample*2051 +
               b"f 000001 000002 000003 000004\n"*513 +
               b"v +3.0\t-2 0 # extra\nf -1 2 1\n" + b"f 1 3 4\n"*11 + b"f 4 3 2")
        expected = np.array([[0.,0.,0.], [1.,0.,0.], [1.,1.,0.], [0.,1.,0.]]*3 +
                            [[-0., 5e-324, np.nextafter(1., 2.)]]*2051 + [[3.,-2.,0.]])
        faces = ([[0,1,2]]*17 + [[8,9,10], [8,10,11]] + [[0,1,2], [0,2,3]]*513 +
                 [[len(expected)-1,1,0]] + [[0,2,3]]*11 + [[3,2,1]])
        for ending in (b"\n", b"\r\n", b"\r"):
            with self.subTest(ending=ending):
                vertices, triangles = mcp.read_obj(BytesIO(raw.replace(b"\n", ending)), len(faces))
                self.assertEqual(vertices.tobytes(), expected.tobytes())
                np.testing.assert_array_equal(triangles, faces)
                self.assertEqual(triangles.dtype, np.int64)
                self.assertTrue(vertices.flags.c_contiguous and triangles.flags.c_contiguous)

    def test_signed_and_attributed_faces_use_current_vertex_count(self):
        square = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"
        attrs = b"vt 0 1\n"*16 + b"vn 0 0 1\n"*16
        tri = b"f +000005/-000001/+000003 -003//+2 7/1\n"
        quad = b"f -4/4/1 -3/3/1 -2/2/1 -1/1/1\n"
        data = (square*2 + attrs + tri*264 + b"f -4 -3 -2\n"*8 +
                square*2 + quad*264)
        expected = [[4, 5, 6]]*272 + [[12, 13, 14], [12, 14, 15]]*264
        # Complete runs, including both eight-row tails, stay batched.
        with patch.object(mcp, "_obj_records", side_effect=AssertionError("unexpected fallback")):
            points, faces = mcp.read_obj(BytesIO(data), len(expected))
        self.assertEqual(len(points), 16)
        np.testing.assert_array_equal(faces, expected)

    def test_signed_and_attributed_batch_validation(self):
        square = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"
        tri = b"f -4/3/2 -3//1 -2/1\n"
        quad = b"f -4 -3 -2 -1\n"
        for data, limit, message in [
            (tri*8 + b"f 1/4 2//2 -0/3/4\n", 9, "vertex index"),
            (tri*8 + b"f -5/1 -3/1 -2/1\nv 0 0 1\n", 9, "vertex index"),
            (tri*8 + b"f -4 -3 +5\nv 0 0 1\n", 9, "vertex index"),
            (quad*7 + b"f -4 -3 -2 -5\n", 16, "vertex index"),
            (quad*8, 15, "at most 15 triangles"),
            (b"f -4/1 -2/3 -3/2 -1/4\n"*8, 16, "convex quads"),
        ]:
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, message):
                mcp.read_obj(BytesIO(square + data), limit)

    def test_records_split_across_short_reads(self):
        class ShortReads(BytesIO):
            def read(self, size):
                return super().read(min(size, 5))

        data = (b"\xef\xbb\xbfv 0 0 0\r\n# ignored f 1 2 3" + b"x"*100 +
                b"\rv 1 0 0\nv 0 1 0\r\nf 1 2 3")
        points, triangles = mcp.read_obj(ShortReads(data), 1)
        np.testing.assert_array_equal(points, [[0,0,0], [1,0,0], [0,1,0]])
        np.testing.assert_array_equal(triangles, [[0,1,2]])

    def test_batches_do_not_bypass_validation(self):
        square = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"
        tri = b"f 1 2 3\n"
        quad = b"f 1 2 3 4\n"
        cases = [
            (tri*8 + b"f 1 2 0\n", 9, "vertex index"),
            (tri*8 + b"f 1 2 5\nv 0 0 1\n", 9, "vertex index"),
            (tri*8 + b"f 1 2 100000000000000000001\n", 9, "vertex index"),
            (quad*9 + b"f 1 3 4 2\n" + quad*8, 36, "convex quads"),
            (tri*9 + quad*8, 24, "at most 24 triangles"),
            (quad*8 + tri*9, 24, "at most 24 triangles"),
            (b"v 1e16 0 0\n"*9 + tri, 1, "coordinates"),
            (b"v 1e999 0 0\n"*9 + tri, 1, "coordinates"),
            (b"v 1e999 0 0\n"*8 + b"v 1.0.0 0 0\n" + tri, 1, "coordinates"),
            (b"v 0 0 0\n"*8 + b"v 1.0.0 0 0\n" + tri, 1, "float"),
            (tri*8 + b"f 1 2\n" + tri*8, 20, "triangles or convex quads"),
        ]
        for data, limit, message in cases:
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, message):
                mcp.read_obj(BytesIO(square + data), limit)

    def test_quad_turns_at_extreme_scales_across_batches(self):
        square = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n"
        for width, height, z in [
            # The cross products are representable but their squares vanish.
            ("1", "1e-200", "0"),
            # Rescaling a very small face must not overflow a shared offset.
            ("1e-310", "1e-320", "1e15"),
        ]:
            with self.subTest(width=width), np.errstate(over="raise", invalid="raise"):
                strip = (f"v 0 0 {z}\nv {width} 0 {z}\nv {width} {height} {z}\n"
                         f"v 0 {height} {z}\n").encode()
                data = square + strip + b"f 1 2 3 4\n"*8192
                _, faces = mcp.read_obj(BytesIO(data + b"f 5 6 7 8\n"), 16386)
                np.testing.assert_array_equal(faces[-2:], [[4,5,6], [4,6,7]])
                with self.assertRaisesRegex(ValueError, "convex quads"):
                    mcp.read_obj(BytesIO(data + b"f 5 7 8 6\n"), 16386)

    def test_vertex_limit_across_batches(self):
        vertices = b"v 0 0 0\n"*500000
        face = b"f 499998 499999 500000\n"*8
        points, triangles = mcp.read_obj(BytesIO(vertices + face), 8)
        self.assertEqual(len(points), 500000)
        self.assertEqual(triangles[-1].tolist(), [499997, 499998, 499999])
        with self.assertRaisesRegex(ValueError, "500000 vertices"):
            mcp.read_obj(BytesIO(vertices + b"v 1 2 3\n" + face), 8)


class OBJExportTest(unittest.TestCase):
    def test_strided_arrays_across_batch_boundaries(self):
        points = (np.arange(1031*4).reshape(-1, 4) / 7)[:, :3]
        points[0] = [-0., 1e-90, 1e15]
        points[512] = [1., np.nextafter(1., 2.), -1e-9]
        ids = np.arange(len(points)-2, dtype=np.int64)
        faces = np.column_stack((ids, ids+1, ids+2))[:, ::-1]
        points.setflags(write=False)
        faces.setflags(write=False)
        data = mcp.encode_mesh("obj", points, faces)
        self.assertIsInstance(data, bytes)
        self.assertTrue(data.startswith(b"v -0.0 1e-90 1000000000000000.0\n"))
        self.assertTrue(data.endswith(b"f 1031 1030 1029\n"))
        vertices, triangles = mcp.read_obj(BytesIO(data), len(faces))
        np.testing.assert_array_equal(vertices, points)
        np.testing.assert_array_equal(triangles, faces)

    def test_assembly_indices_and_preview_offsets(self):
        ball = mcp.md.Manifold.sphere(1, 48)
        parts = {"one": dict(solid=ball), "two": dict(solid=ball.translate((3, 0, 0)))}
        shifts = {"one": np.zeros(3), "two": np.array([0., 0., 5.])}
        data, preview, faces, translations = mcp.export_geometry(parts, shifts)
        self.assertEqual(translations, {"one": [0, 0, 0], "two": [3, 0, 0]})
        groups = [line for line in data.splitlines() if line.startswith(b"o ")]
        self.assertEqual(groups, [b"o one", b"o two"])
        points, triangles = mcp.read_obj(BytesIO(data), len(faces))
        np.testing.assert_array_equal(triangles, faces)
        # Face indices are global. Only the preview gets the exploded shifts.
        for i, (name, part) in enumerate(parts.items()):
            mesh = part["solid"].to_mesh64()
            n, m = len(mesh.vert_properties), len(mesh.tri_verts)
            xyz = mesh.vert_properties[:, :3]
            np.testing.assert_array_equal(points[i*n:(i+1)*n], xyz)
            np.testing.assert_array_equal(preview[i*n:(i+1)*n], xyz + shifts[name])
            np.testing.assert_array_equal(triangles[i*m:(i+1)*m], mesh.tri_verts + i*n)


class ThreeMFExportTest(unittest.TestCase):
    def test_multiple_batches_round_trip(self):
        mesh = mcp.md.Manifold.sphere(1, 68).to_mesh64()
        points = mesh.vert_properties[:, :3]
        faces = np.asarray(mesh.tri_verts, dtype=np.int64)[:, ::-1]
        data = three_mf.package(points, faces)
        with ZipFile(BytesIO(data)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.getinfo("3D/3dmodel.model").compress_type, ZIP_DEFLATED)
        vertices, triangles, unit = three_mf.unpack(BytesIO(data))
        self.assertEqual(unit, "millimeter")
        np.testing.assert_array_equal(vertices, points)
        np.testing.assert_array_equal(triangles, faces)

    def test_uncompressed_size_includes_closing_tags(self):
        mesh = mcp.md.Manifold.cube().to_mesh64()
        points, faces = mesh.vert_properties[:, :3], mesh.tri_verts
        with ZipFile(BytesIO(three_mf.package(points, faces))) as archive:
            size = archive.getinfo("3D/3dmodel.model").file_size
        with patch.object(three_mf, "LIMIT", size):
            three_mf.package(points, faces)
        with patch.object(three_mf, "LIMIT", size - 1):
            with self.assertRaisesRegex(ValueError, "Reduce mesh size"):
                three_mf.package(points, faces)


class ThreeMFImportTest(unittest.TestCase):
    vertices = ('<vertex x="-0" y="3.5" z="0"/><vertex x="1" y="0" z="0"/>'
                '<vertex x="0" y="1" z="1e-9"/>')
    triangle = '<triangle v1="2" v2="0" v3="1"/>'

    def read_mesh(self, vertices, triangles, prefix="", *, transform=None, unit="millimeter"):
        data = BytesIO()
        placement = f' transform="{transform}"' if transform is not None else ""
        with ZipFile(data, "w", ZIP_DEFLATED) as archive:
            archive.writestr("_rels/.rels", f'<Relationships xmlns="{three_mf.REL}">'
                             f'<Relationship Target="/part.model" Id="r" Type="{three_mf.MODEL}"/>'
                             '</Relationships>')
            archive.writestr("part.model", f'{prefix}<model unit="{unit}" '
                             f'xmlns="{three_mf.CORE}" xmlns:e="urn:extra">'
                             '<resources><object id="5"><mesh>'
                             f'<vertices>{vertices}</vertices><triangles>{triangles}</triangles>'
                             f'</mesh></object></resources><build><item objectid="5"{placement}/></build></model>')
        return three_mf.unpack(data)

    def test_transformed_positions_survive_cancellation(self):
        # The nearest X vertex is itself offset from the translation center.
        # The Y shear is smaller than one step at the original X position.
        vertices = ('<vertex x="1000000000000000.125" y="0" z="0"/>'
                    '<vertex x="1000000000000000.25" y="0" z="0"/>'
                    '<vertex x="1000000000000000.125" y="0.03125" z="2"/>'
                    '<vertex x="-1e16" y="0" z="0"/>')  # Unused.
        transform = "1.5 0 0 1 1 0 0 0 -1 -1500000000000000 0 5"
        points, faces, _ = self.read_mesh(vertices, self.triangle, transform=transform)
        np.testing.assert_array_equal(points, [[.1875, 0, 5], [.375, 0, 5], [.21875, .03125, 3]])
        np.testing.assert_array_equal(faces, [[2, 1, 0]])
        # The same detail is representable even after only partial cancellation.
        partial = transform.replace("-1500000000000000", "-1400000000000000")
        shifted, _, _ = self.read_mesh(vertices, self.triangle, transform=partial)
        np.testing.assert_array_equal(shifted[:, 0] - 1e14, points[:, 0])

    def test_decimal_vertices_recovered_before_rounding(self):
        # The first two coordinates become identical if parsed as float64
        # before placement, even though their translated values are distinct.
        vertices = ('<vertex x="1000000000000000.1" y="0" z="0"/>' +
                    '<vertex x="1e16" y="0" z="0"/>'*511 +  # Unused rows span the batch boundary.
                    '<vertex x=" 1000000000000000.12 " y="0" z="0"/>'
                    '<vertex x="1000000000000000.1" y="1" z="0"/>')
        triangle = '<triangle v1="513" v2="0" v3="512"/>'
        transform = "1 0 0 0 1 0 0 0 1 -1000000000000000.1 0 0"
        points, faces, _ = self.read_mesh(vertices, triangle, transform=transform)
        np.testing.assert_array_equal(points, [[0, 0, 0], [.02, 0, 0], [0, 1, 0]])
        np.testing.assert_array_equal(faces, [[2, 0, 1]])

    def test_separated_shells_cannot_hide_local_detail(self):
        # A distant second shell prevents centering the whole model in X.
        vertices = ('<vertex x="500000000000000" y="0" z="0"/>'
                    '<vertex x="500000000000000.0625" y="0" z="0"/>'
                    '<vertex x="500000000000000" y="1" z="0"/>'
                    '<vertex x="-1" y="0" z="0"/><vertex x="1" y="0" z="0"/>'
                    '<vertex x="0" y="1" z="0"/>')
        triangles = self.triangle + '<triangle v1="3" v2="4" v3="5"/>'
        transform = "1.5 0 0 0 1 0 0 0 1 -750000000000000 0 0"
        points, faces, _ = self.read_mesh(vertices, triangles, transform=transform)
        np.testing.assert_array_equal(points[:3], [[0, 0, 0], [.09375, 0, 0], [0, 1, 0]])
        np.testing.assert_array_equal(points[3:, 0] + 7.5e14, [-1.5, 1.5, 0])
        np.testing.assert_array_equal(faces, [[2, 0, 1], [3, 4, 5]])

    def test_decimal_scale_and_translation_before_unit_conversion(self):
        vertices = ('<vertex x="-1000000000000000" y="0" z="0"/>'
                    '<vertex x="-1000000000000001" y="1" z="0"/>'
                    '<vertex x="-1000000000000002" y="0" z="1"/>')
        transform = "0.1 0 0 0 1 0 0 0 1 100000000000000.005 2 -4"
        points, faces, unit = self.read_mesh(vertices, self.triangle, transform=transform, unit="meter")
        self.assertEqual(unit, "meter")
        np.testing.assert_allclose(points, [[5, 2000, -4000], [-95, 3000, -4000],
                                            [-195, 2000, -3000]], rtol=1e-15)
        np.testing.assert_array_equal(faces, [[2, 0, 1]])

    def test_convert_units_before_rounding_vertex_coordinates(self):
        for unit, value, mm in [
            ("micron", "1.7e-2", .000017), ("centimeter", ".011", .11),
            ("inch", "0.007", .1778), ("foot", ".003", .9144), ("meter", "1.001", 1001.),
        ]:
            with self.subTest(unit=unit):
                vertices = (f'<vertex x="{value}" y="0" z="-0"/>'
                            f'<vertex x="0" y="-{value}" z="0"/>'
                            f'<vertex x="0" y="0" z="{value}"/>')
                points, faces, source = self.read_mesh(vertices, self.triangle, unit=unit)
                self.assertEqual(source, unit)
                np.testing.assert_array_equal(points, np.diag([mm, -mm, mm]))
                self.assertTrue(np.signbit(points[0, 2]))
                np.testing.assert_array_equal(faces, [[2, 0, 1]])

    def test_build_translation_and_units_preserve_adjacent_planes(self):
        # Translating in cm and rounding before converting to mm collapses
        # the first edge and doubles the next one. Both fit in float64 mm.
        vertices = ('<vertex x=".025" y="0" z="0"/>'
                    '<vertex x=".0375" y="0" z=".1"/>'
                    '<vertex x=".05" y=".1" z="0"/>')
        # Shear Y by Z and reflect Z, using the source Z in two output axes.
        transform = "1 0 0 0 1 0 0 1 -1 80000000000000 0 0"
        points, faces, _ = self.read_mesh(vertices, self.triangle, transform=transform,
                                          unit="centimeter")
        np.testing.assert_array_equal(points - [8e14, 0, 0],
                                      [[.25, 0, 0], [.375, 1, -1], [.5, 1, 0]])
        np.testing.assert_array_equal(faces, [[2, 1, 0]])

    def test_unit_conversion_rejects_malformed_decimal_fields(self):
        for value in ("1.2.3", "1__2"):
            vertices = (f'<vertex x="{value}" y="0" z="0"/>'
                        '<vertex x="0" y="1" z="0"/><vertex x="0" y="0" z="1"/>')
            for transform in (None, "1 0 0 0 1 0 0 0 1 0 0 0"):
                with self.subTest(value=value, transform=transform), self.assertRaises(ValueError):
                    self.read_mesh(vertices, self.triangle, transform=transform, unit="inch")

    def test_tiny_invertible_transform_preserves_winding(self):
        # Its determinant underflows float64, but each transformed coordinate fits.
        vertices = ('<vertex x="1e110" y="0" z="0"/><vertex x="0" y="1e110" z="0"/>'
                    '<vertex x="0" y="0" z="1e110"/>')
        for sign in (1, -1):
            transform = f"{sign}e-110 0 0 0 1e-110 0 0 0 1e-110 0 0 0"
            points, faces, _ = self.read_mesh(vertices, self.triangle, transform=transform)
            np.testing.assert_allclose(points, np.diag([sign, 1, 1]), rtol=1e-15)
            np.testing.assert_array_equal(faces, [[2, 0, 1] if sign > 0 else [2, 1, 0]])

    def test_only_direct_core_rows_are_counted(self):
        # Ignore both extension tags and Core rows nested in extension data.
        vertices = '<e:vertex/><e:extra><vertex/></e:extra>' + self.vertices
        triangles = self.triangle + '<e:triangle/><e:extra><triangle/></e:extra>'
        with patch.object(three_mf, "FACES", 1):
            points, faces, unit = self.read_mesh(vertices, triangles)
        self.assertEqual(unit, "millimeter")
        self.assertTrue(np.signbit(points[0, 0]))
        np.testing.assert_array_equal(points, [[0, 3.5, 0], [1, 0, 0], [0, 1, 1e-9]])
        np.testing.assert_array_equal(faces, [[2, 0, 1]])

    def test_check_limits_before_converting_an_extra_row(self):
        with patch.object(three_mf, "FACES", 1):
            with self.assertRaisesRegex(ValueError, "Too many 3MF vertices"):
                self.read_mesh(self.vertices + '<vertex/>', self.triangle)
            with self.assertRaisesRegex(ValueError, "Too many 3MF triangles"):
                self.read_mesh(self.vertices, self.triangle + '<triangle/>')
        for vertices, triangles in (("", self.triangle), (self.vertices, "")):
            with self.assertRaisesRegex(ValueError, "non-empty"):
                self.read_mesh(vertices, triangles)

    def test_model_dtd_is_forbidden(self):
        with self.assertRaises(DTDForbidden):
            self.read_mesh(self.vertices, self.triangle, "<!DOCTYPE model>")


class InspectionEdgesTest(unittest.TestCase):
    def test_edge_runs(self):
        # Include self-edges, reversed pairs, conflicts and longer runs.
        for indices in product(range(3), repeat=6):
            faces = np.array(indices, dtype=np.int64).reshape(2, 3)
            incidence = defaultdict(list)
            for face in faces.tolist():
                for a, b in zip(face, face[1:] + face[:1]):
                    incidence[min(a, b), max(a, b)].append(a < b)
            expected = (
                sum(len(v) == 1 for v in incidence.values()),
                sum(len(v) > 2 for v in incidence.values()),
                sum(len(v) == 2 and v[0] == v[1] for v in incidence.values()),
            )
            self.assertEqual(mcp.edge_counts(faces, 3), expected, indices)

    def test_wide_indices_and_mixed_incidence(self):
        faces = np.array([[0, 1, 2], [0, 1, 3], [1, 0, 1499999],
                          [2, 0, 1499998]], dtype=np.int64)
        original = faces.copy()
        self.assertEqual(mcp.edge_counts(faces, 1500000), (7, 1, 1))
        np.testing.assert_array_equal(faces, original)


class MeshRepairTest(unittest.TestCase):
    def test_repair_reorients_closed_shell_in_face_order(self):
        mesh = mcp.md.Manifold.sphere(1, 64).to_mesh64()
        points = mesh.vert_properties[:, :3] + [1e12, -1e12, 0]
        faces = np.array(mesh.tri_verts[::-1], dtype=np.int64)
        faces[1::3] = faces[1::3, [2, 0, 1]]
        for stride, fill in product((len(faces), 3), (False, True)):
            with self.subTest(stride=stride, fill=fill):
                # Include the first face so its winding cannot be assumed correct.
                mixed = faces.copy()
                mixed[::stride] = faces[::stride, ::-1]
                mixed.flags.writeable = False
                vertices, repaired, patches = mesh_ops.repair_mesh(points, mixed, fill)
                self.assertEqual(patches, 0)
                np.testing.assert_array_equal(vertices[repaired], points[faces])

    def test_repair_rejects_contradictory_winding_cycle(self):
        # Six-vertex triangulation of the projective plane. Every edge has
        # two incident faces, but no assignment can orient all of them.
        t = np.arange(6, dtype=float)
        points = np.column_stack((t, t**2, t**3))
        faces = np.array([[0,1,2], [0,2,3], [0,3,4], [0,4,5], [0,5,1],
                          [1,2,4], [2,3,5], [3,4,1], [4,5,2], [5,1,3]])
        self.assertEqual(mcp.edge_counts(faces, len(points))[:2], (0, 0))
        for fill in (False, True):
            with self.assertRaisesRegex(ValueError, "Open or nonmanifold"):
                mesh_ops.repair_mesh(points, faces, fill)

    def test_repair_keeps_mixed_winding_shells_separate(self):
        # Two tetrahedra touch only at vertex zero. Both need winding fixes.
        points = np.vstack((np.zeros(3), np.eye(3), -np.eye(3)))
        faces = np.array([[0,1,2], [0,1,3], [0,3,2], [1,2,3]])
        both = np.vstack((faces, np.where(faces, faces+3, 0)))
        with self.assertRaisesRegex(ValueError, "one connected shell"):
            mesh_ops.repair_mesh(points, both, False)

    def test_repair_welds_signed_zero_but_preserves_one_step_gap(self):
        points = np.array([[1., 0, 0], [np.nextafter(1., 2.), 0, 0],
                           [1., 1, 0], [1., 0, 1]])
        faces = np.array([[2, 1, 0], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        # Split every corner and insert a reversed and a cyclic duplicate.
        copies = np.vstack((faces[:2], faces[0, ::-1], faces[2:], [2, 3, 1]))
        corners = points[copies].reshape(-1, 3)
        corners[::2] = np.where(corners[::2] == 0, -0., corners[::2])
        triangles = np.arange(len(corners)).reshape(-1, 3)
        corners.flags.writeable = triangles.flags.writeable = False
        vertices, repaired, patches = mesh_ops.repair_mesh(corners, triangles, False)
        self.assertEqual(patches, 0)
        np.testing.assert_array_equal(vertices, points[[0, 3, 2, 1]])
        # The first copy of vertex zero has negative Y and Z zeros.
        self.assertTrue(np.signbit(vertices[0, 1:]).all())
        np.testing.assert_array_equal(vertices[repaired], points[faces])

    def test_repair_filters_degenerate_faces_across_batches(self):
        # Only the first vertex is unused initially. The midpoint also
        # becomes unused once the collinear faces are removed.
        points = np.array([[99., 0, 0], [0, 0, 0], [1, 0, 0],
                           [0, 1, 0], [0, 0, 1], [.5, 0, 0]])
        faces = np.array([[1, 3, 2], [1, 2, 4], [1, 4, 3], [2, 3, 4]])
        triangles = np.tile(faces[0], (65539, 1))
        triangles[32767:32769] = [[1, 5, 2], [2, 2, 4]]
        triangles[-4:] = [faces[1], faces[2], [1, 5, 2], faces[3]]
        vertices, repaired, patches = mesh_ops.repair_mesh(points, triangles, False)
        self.assertEqual((len(vertices), patches), (4, 0))
        np.testing.assert_array_equal(vertices[repaired], points[faces])
        with self.assertRaisesRegex(ValueError, "No nondegenerate triangles"):
            mesh_ops.repair_mesh(points, triangles[32767:32769], True)


class InspectionGeometryTest(unittest.TestCase):
    def test_small_projected_areas_are_independent_of_first_corner(self):
        # n*n and (n-1)*(n+1) round to the same float. The two nonzero
        # components of the exact cross product have opposite signs.
        n = 2**27
        points = np.array([[0., 0, 0], [n, n-1, n], [n+1, n, n+1]])
        faces = np.array([[0, 1, 2], [1, 2, 0], [2, 0, 1]])
        for axis in range(3):
            xyz = np.roll(points, axis, axis=1)
            expected = np.tile(np.roll([-1., 0, 1], axis), (3, 1))
            for order, sign in ((faces, 1), (faces[:, ::-1], -1)):
                normals, = mesh_ops.triangle_normals(xyz, order)
                np.testing.assert_array_equal(normals, expected*sign)
                report = mcp.inspect_mesh("narrow.obj", xyz, order)
                self.assertEqual(report.degenerate_triangles, 0)
                self.assertAlmostEqual(report.surface_area, 3*2**.5/2)

        # Exactly on y=3x. Subtraction at the distant endpoint previously
        # invented a triangle with area 2**28 instead of identifying a line.
        x = np.array([2.**40, 0., 65*2.**-20])
        line = np.column_stack((x, 3*x, np.zeros(3)))
        report = mcp.inspect_mesh("line.obj", line, faces)
        self.assertEqual((report.degenerate_triangles, report.surface_area), (3, 0.))
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            mcp.check_triangle_areas(line, faces[:1])

    def test_section_area_limit_applies_to_each_hole(self):
        outer = np.array([[0,0], [1024,0], [1024,1024], [0,1024]], dtype=float)
        # Both widths lose 0.0625 on export. Only the narrower hole
        # exceeds 0.1% of its own area, a tiny fraction of the whole plate.
        for width in (64.0625, 60.0625):
            hole = np.array([[1,1], [1,2], [1+width,2], [1+width,1]])
            if width > 64:
                mcp.section_bytes([outer, hole], "svg", (-1e15, -1e15))
            else:
                with self.assertRaisesRegex(ValueError, "contour area"):
                    mcp.section_bytes([outer, hole], "svg", (-1e15, -1e15))

    def test_translated_tetrahedron_volume_and_winding(self):
        # One representable step at either coordinate limit. The unused
        # vertex at zero must not affect the origin used to measure volume.
        side = 0.125
        tetra = np.vstack((np.zeros(3), np.eye(3))) * side
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        for lo in (1e15 - side, -1e15):
            points = np.vstack((tetra + lo, np.zeros(3)))
            points.setflags(write=False)
            report = mcp.inspect_mesh("far.obj", points, faces)
            self.assertTrue(report.solid_check_passed)
            self.assertEqual(report.unused_vertices, 1)
            self.assertEqual(report.bounds_min, [lo] * 3)
            self.assertEqual(report.bounds_max, [lo + side] * 3)
            self.assertAlmostEqual(report.volume, side**3 / 6, places=16)
            inverted = mcp.inspect_mesh("inverted.obj", points, faces[:, ::-1])
            self.assertIsNone(inverted.volume)

    def test_distant_tetrahedra_keep_their_signed_volume(self):
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        triangles = np.vstack((faces, faces + 4))
        for side in (2**-10, 2**-13):
            with self.subTest(side=side):
                tetra = np.vstack((np.zeros(3), np.eye(3))) * side
                points = np.vstack((tetra - 1e12, tetra + 1e12))
                report = mcp.inspect_mesh("pair.obj", points, triangles)
                self.assertTrue(report.solid_check_passed)
                np.testing.assert_allclose(report.volume, side**3 / 3, rtol=1e-12, atol=0)
                inverted = mcp.inspect_mesh("inverted.obj", points, triangles[:, ::-1])
                self.assertIsNone(inverted.volume)

    def test_distant_solids_subtract_the_inner_shell(self):
        cube = mcp.md.Manifold.cube((2, 2, 2), center=True).to_mesh64()
        xyz = cube.vert_properties[:, :3]
        faces = np.asarray(cube.tri_verts, dtype=np.int64)
        # Two 4x4x4 cubes, with a 2x2x2 cavity in the second.
        points = np.vstack((2*xyz - 1e12, 2*xyz + 1e12, xyz + 1e12))
        triangles = np.vstack((faces, faces + 8, faces[:, ::-1] + 16))
        solid, volume = mcp.validate_mesh_with_volume(points, triangles)
        self.assertAlmostEqual(volume, 120, places=10)
        self.assertEqual(tuple(solid.bounding_box()), (-1e12-2,)*3 + (1e12+2,)*3)

    def test_thin_shell_keeps_the_sign_of_its_cavity(self):
        # A smaller copy lies inside the tetrahedron. Subtracting its
        # volume must survive both a change of coordinate scale and winding.
        far, short = 2.**30, 2.**-24
        outer = np.array([[far, far, 0], [0., 0, 0], [short, 0, 0], [0, 0, 1]])
        inner = outer/16 + [far/1024 + short/4, far/1024, .25]
        points = np.vstack((outer, inner))
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        triangles = np.vstack((faces, faces[:, ::-1]+4))
        expected = far*short*(1-1/16**3)/6
        for order in (triangles, triangles[::-1]):
            report = mcp.inspect_mesh("cavity.obj", points, order)
            self.assertEqual(report.volume, expected)
            with patch.object(mesh_ops, "_FACE_BATCH", 3):
                self.assertEqual(mesh_ops.signed_volume(points, order), expected)

    def test_small_area_and_true_degeneracy(self):
        # The cross product is representable, but squaring its components
        # underflows. Only the triangle with a repeated corner is degenerate.
        side = 1e-90
        points = np.array([[0., 0., 0.], [side, 0., side], [0., side, side]])
        faces = np.array([[0, 1, 2], [0, 1, 1]], dtype=np.int64)
        report = mcp.inspect_mesh("tiny.obj", points, faces)
        self.assertEqual(report.degenerate_triangles, 1)
        np.testing.assert_allclose(report.surface_area, 3**0.5 * side**2 / 2,
                                   rtol=1e-14, atol=0)

    def test_preview_at_tiny_scale(self):
        points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., 0.]])
        faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)
        expected = mcp.render_views(points, faces, 128)
        tiny = points * 1e-180
        tiny.setflags(write=False)
        self.assertEqual(mcp.render_views(tiny, faces, 128), expected)
        with self.assertRaisesRegex(ValueError, "No visible geometry"):
            mcp.render_views(np.zeros_like(points), faces, 128)

    def test_preview_only_uses_referenced_vertices(self):
        points = np.full((65538, 3), 1e15)
        ids = np.array([65537, 2, 42, 9])
        points[ids] = [[0, 0, 0], [2, 0, 1], [0, 1, 0], [2, 1, 1]]
        faces = np.array([[0, 1, 2], [2, 1, 3]])
        sparse = ids[faces]
        points.setflags(write=False)
        sparse.setflags(write=False)
        expected = mcp.render_views(points[ids], faces, 128)
        self.assertEqual(mcp.render_views(points, sparse, 128), expected)

    @patch.object(mesh_ops, "_FACE_BATCH", 1)
    def test_preview_depth_and_ties_across_batches(self):
        # The sloped face passes through the flat face at the center pixel.
        points = np.array([[-1,-1,0], [1,-1,0], [0,1,0],
                           [-1,-1,-1], [1,-1,1], [0,1,0]], dtype=float)
        faces = np.array([[0,1,2], [3,4,5]])

        def top_row(order):
            with Image.open(BytesIO(mcp.render_views(points, order, 128))) as image:
                return [image.getpixel((x, 192)) for x in (58, 64, 70)]

        flat, tie, slope = top_row(faces)
        self.assertNotEqual(flat, slope)
        self.assertEqual(tie, flat)
        self.assertEqual(top_row(faces[::-1]), [flat, slope, slope])

    @patch.object(mesh_ops, "_FACE_BATCH", 128)
    def test_preview_edge_on_walls_do_not_exhaust_overlap_budget(self):
        # In the top view the long walls project to diagonal lines with
        # over 100M bounding-box pixels. Only the end caps should draw.
        expected = mcp.render_views(*diagonal_box(1), 384)
        self.assertEqual(mcp.render_views(*diagonal_box(512), 384), expected)

    def test_preview_narrow_scans_match_full_rectangles(self):
        # Opposite slopes, an almost horizontal edge and a wide background.
        # The first two faces share pixels on exact integer boundaries.
        screen = np.array([
            [[2, 2, 1], [61, 61, 1], [22, 27, 1]],
            [[2, 60, 1], [60, 2, 1], [32, 27.25, 1]],
            [[3, 7, 2], [61, 8, 2], [31, 7.5, 3]],
            [[1, 1, 0], [62, 1, 0], [32, 62, 0]],
        ], dtype=float)
        colors = np.arange(1, 13, dtype=np.uint8).reshape(-1, 3)
        for order in ((0, 1, 2), (2, 0, 1), (1, 0, 2)):
            vertices = screen[:, order].reshape(-1, 3)
            faces = np.arange(len(vertices)).reshape(-1, 3)
            mins, ranges, active = mesh_ops._pixel_bounds(vertices, faces)
            boxes = np.floor(screen[:, :, :2].max(axis=1)).astype(np.int32) - mins + 1
            np.testing.assert_array_equal(active, np.arange(4))
            self.assertTrue(np.all(ranges[:3, 0] < boxes[:3, 0]))
            np.testing.assert_array_equal(ranges[3], boxes[3])

            def draw(bounds):
                depth = np.full((64, 64), -np.inf)
                pixels = np.zeros((64, 64, 3), dtype=np.uint8)
                mesh_ops.rasterize(vertices[faces], colors, mins, bounds, depth, pixels)
                return depth, pixels

            reference = draw(boxes)
            # Split rows and depth ties across pixel batches.
            with patch.object(mesh_ops, "_PIXEL_BATCH", 127):
                actual = draw(ranges)
            for layer, expected in zip(actual, reference):
                np.testing.assert_array_equal(layer, expected)

    def test_preview_projected_area_cutoff_keeps_both_windings(self):
        below = np.nextafter(1e-10, 0.)
        points = np.array([[0,0,0], [1,0,0], [0,below,0], [0,1e-10,0]])
        faces = np.array([[0,1,2], [0,1,3], [0,3,1]])
        _, _, active = mesh_ops._pixel_bounds(points, faces)
        np.testing.assert_array_equal(active, [1, 2])

    def test_preview_narrow_scans_still_count_towards_budget(self):
        # Even three candidate pixels per row exceed the cap across batches.
        points = np.array([[1., 1., 0.], [750., 750., 0.], [301., 300.5, 0.]])
        faces = np.tile([0, 1, 2], (40000, 1))
        with self.assertRaisesRegex(ValueError, "Excessive overlap"):
            mesh_ops._pixel_bounds(points, faces)

    @patch.object(mesh_ops, "_FACE_BATCH", 128)
    def test_preview_checks_whole_view_budget_before_rasterizing(self):
        points = np.array([[-1,0,-1], [1,0,-1], [0,0,1]], dtype=float)
        faces = np.tile([0,1,2], (512, 1))
        with patch.object(mesh_ops, "rasterize") as draw:
            with self.assertRaisesRegex(ValueError, "Excessive overlap"):
                mcp.render_views(points, faces, 768)
            draw.assert_not_called()

    def test_sparse_indices_and_degenerate_last_face(self):
        points = np.full((65538, 3), 1e9)
        points[1] = -1e9
        points[[0, 42, 65536, 65537]] = [(2, 3, -4), (5, 3, -4), (2, 7, -4), (-7, 1, 8)]
        faces = np.tile(np.array([65536, 0, 42], dtype=np.int64), (32769, 1))
        # The final face contributes bounds and a used index, but no area.
        faces[-1] = [42, 65537, 65537]
        points.setflags(write=False)
        faces.setflags(write=False)
        report = mcp.inspect_mesh("sparse.obj", points, faces)
        self.assertEqual(report.vertices, len(points))
        self.assertEqual(report.unused_vertices, len(points)-4)
        self.assertEqual(report.triangles, len(faces))
        self.assertEqual(report.degenerate_triangles, 1)
        self.assertEqual(report.surface_area, 6*32768)
        self.assertEqual(report.bounds_min, [-7, 1, -4])
        self.assertEqual(report.bounds_max, [5, 7, 8])
        self.assertEqual(report.dimensions_xyz, [12, 6, 12])

    def test_validation_checks_the_partial_final_batch(self):
        # Each tetrahedron has paired, oppositely directed edges. Only the
        # final triangle is collinear, so edge checks alone cannot catch it.
        tetra = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=float)
        faces = np.array([[0, 1, 3], [1, 2, 3], [2, 0, 3], [0, 2, 1]], dtype=np.int64)
        points = np.tile(tetra, (8193, 1))
        points[-2] = [2, 0, 0]
        triangles = (faces + 4*np.arange(8193)[:, None, None]).reshape(-1, 3)
        with self.assertRaisesRegex(ValueError, "Degenerate triangles"):
            mcp.validate_mesh(points, triangles)


class InspectionCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file = self.folder / "part.obj"
        self.file.write_bytes(triangle(2))
        output = patch.object(mcp, "OUTPUT", self.folder)
        output.start()
        self.addCleanup(output.stop)
        mcp._inspections.clear()
        self.addCleanup(mcp._inspections.clear)

    def test_preview_subdivided_slanted_walls(self):
        from base64 import b64decode

        # At the default resolution the top-view boxes alone span over
        # 105 million pixels. Subdivision leaves the visible solid unchanged.
        points, faces = slanted_box(512)
        expected = mcp.render_views(*slanted_box(1), 384)
        for fmt in ("obj", "stl"):
            path = self.file.with_suffix("."+fmt)
            path.write_bytes(mcp.encode_mesh(fmt, points, faces))
            result = mcp.sculta_render(path.name, expected_xyz=(102, 103.25, 10))
            self.assertTrue(result.structuredContent["solid_check_passed"])
            self.assertTrue(result.structuredContent["dimensions_match"])
            self.assertEqual(result.structuredContent["triangles"], 4100)
            self.assertEqual(Path(result.content[0].text).read_bytes(), expected)
            self.assertEqual(b64decode(result.content[1].data), expected)

    def test_import_and_export_at_coordinate_limit(self):
        side = 0.125
        points = np.vstack((np.zeros(3), np.eye(3))) * side - 1e15
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        self.file.write_bytes(mcp.encode_mesh("obj", points, faces))
        base = mcp.Part(op="base", shape="model", filename=self.file.name)
        composed = mcp.sculta_compose([base])
        processed = mcp.save_processed("part", "obj", points, faces, len(faces))
        for result in (composed, processed):
            self.assertAlmostEqual(result.volume, side**3 / 6, places=16)
            report = mcp.sculta_inspect(Path(result.path).name)
            self.assertEqual(report.bounds_min, [-1e15]*3)
            self.assertEqual(report.dimensions_xyz, [side]*3)
            self.assertAlmostEqual(report.volume, result.volume, places=16)
        self.file.write_bytes(mcp.encode_mesh("obj", points, faces[:, ::-1]))
        before = set(self.folder.iterdir())
        with self.assertRaisesRegex(ValueError, "volume"):
            mcp.sculta_compose([base])
        self.assertEqual(set(self.folder.iterdir()), before)

    def test_import_scale_rotate_and_return_to_origin(self):
        # One source ULP along X. Scaling it in world coordinates rounds
        # the width from 1.5 ULPs to 2 before the translation can cancel.
        d = 5e11
        side = np.spacing(d)
        box = mcp.md.Manifold.cube((side, 2, 4)).to_mesh64()
        points = box.vert_properties[:, :3] + [d, 0, 0]
        faces = np.asarray(box.tri_verts, dtype=np.int64)
        self.file.write_bytes(mcp.encode_mesh("obj", points, faces))
        base = mcp.Part(op="base", shape="model", filename=self.file.name,
                        scale=[1.5, 1, 1], rotate_deg=[90, 0, 90], translate=[7, -1.5*d, 3])
        for fmt in ("obj", "stl"):
            with self.subTest(fmt=fmt):
                result = mcp.sculta_compose([base], fmt)
                report = mcp.sculta_inspect(Path(result.path).name)
                self.assertEqual(report.bounds_min, [7, 0, 3])
                self.assertEqual(report.dimensions_xyz, [4, 1.5*side, 2])
                self.assertEqual(result.dimensions_xyz, report.dimensions_xyz)
                self.assertEqual(result.volume, 12*side)
                self.assertEqual(report.volume, result.volume)

    def test_import_decimal_unit_conversion(self):
        box = mcp.md.Manifold.cube((1, 2, 3)).to_mesh64()
        faces = np.asarray(box.tri_verts, dtype=np.int64)
        # A one-unit edge is still representable in binary STL at 1e7.
        for fmt, distance in (("obj", 1e12), ("stl", 1e7)):
            with self.subTest(fmt=fmt):
                path = self.file.with_suffix("."+fmt)
                points = box.vert_properties[:, :3] - [distance, 0, 0]
                path.write_bytes(mcp.encode_mesh(fmt, points, faces))
                base = mcp.Part(op="base", shape="model", filename=path.name,
                                scale=[.001]*3, translate=[distance/1000, 0, 0])
                result = mcp.sculta_compose([base])
                report = mcp.sculta_inspect(Path(result.path).name)
                self.assertEqual(report.bounds_min, [0, 0, 0])
                self.assertEqual(report.dimensions_xyz, [.001, .002, .003])
                self.assertAlmostEqual(report.volume, 6e-9, delta=1e-21)

    def test_section_distant_solids_and_enclosed_void(self):
        from xml.etree import ElementTree
        import ezdxf

        cube = mcp.md.Manifold.cube((2, 2, 2), center=True).to_mesh64()
        xyz = cube.vert_properties[:, :3]
        faces = np.asarray(cube.tri_verts, dtype=np.int64)
        # A hollow 4x4 section and a separate 2x2 square. The inner shell
        # can be returned separately by the kernel at these coordinates.
        d = 1e12
        for axis, direction, fmt in (("z", 0, "svg"), ("x", 1, "dxf"), ("y", 0, "svg")):
            with self.subTest(axis=axis, fmt=fmt):
                shift = np.zeros(3)
                shift[direction] = d
                local = np.vstack((2*xyz - shift, xyz - shift, xyz + shift))
                points = np.roll(local, "zxy".index(axis), axis=1)
                triangles = np.vstack((faces, faces[:, ::-1] + 8, faces + 16))
                self.file.write_bytes(mcp.encode_mesh("obj", points, triangles))
                result = mcp.sculta_section(self.file.name, axis=axis, format=fmt)
                self.assertEqual((result.area, result.perimeter, result.contours), (16, 32, 3))
                expected = [4., 4.]
                expected[direction] = 2*d + 3
                self.assertEqual(result.dimensions_uv, expected)
                if fmt == "svg":
                    path = ElementTree.parse(result.path).getroot()[0].attrib["d"]
                    loops = [np.fromstring(s.strip("M "), sep=" ").reshape(-1, 2)
                             for s in path.split("Z") if s.strip()]
                else:
                    lines = ezdxf.readfile(result.path).modelspace().query("POLYLINE")
                    loops = [np.array([(p.x, p.y) for p in line.points()]) for line in lines]
                self.assertCountEqual([(p[:, direction].min(), p[:, direction].max()) for p in loops],
                                      [(-d-2, -d+2), (-d-1, -d+1), (d-1, d+1)])

    def test_section_rechecks_gaps_after_separating_a_long_bar(self):
        unit = mcp.md.Manifold.cube((1, 1, 1), center=True).to_mesh64()
        xyz = unit.vert_properties[:, :3]
        faces = np.asarray(unit.tri_verts, dtype=np.int64)
        d = 1e12
        # The bar bridges the entire X gap between the cubes, but is
        # separate along Y. Its own very narrow section must survive too.
        length = 2*d + 4
        points = np.vstack((8*xyz + [d, 0, 0], 2*xyz - [d, 0, 0],
                            xyz*[length, 1, 2] + [0, 500, 0]))
        triangles = np.vstack((faces, faces + 8, faces + 16))
        self.file.write_bytes(mcp.encode_mesh("obj", points, triangles))
        result = mcp.sculta_section(self.file.name)
        self.assertEqual(result.contours, 3)
        self.assertEqual(result.area, length + 68)
        self.assertEqual(result.perimeter, 2*(length+1) + 40)
        # The larger cube extends two units beyond the bar on the right.
        self.assertEqual(result.dimensions_uv, [2*d+6, 504.5])

    def test_section_rejects_partial_drawing_when_a_distant_loop_collapses(self):
        # The cube is easy to draw, but half-way up the tetrahedron its
        # section corners fall between adjacent world coordinates.
        cube = mcp.md.Manifold.cube((20, 20, 2), center=True).to_mesh64()
        tetra = np.vstack((np.zeros(3), np.eye(3))) * .125 + [-1e15, -1e15, 0]
        points = np.vstack((tetra, cube.vert_properties[:, :3]))
        faces = np.vstack(([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
                           np.asarray(cube.tri_verts, dtype=np.int64) + 4))
        self.file.write_bytes(mcp.encode_mesh("obj", points, faces))
        for fmt in ("svg", "dxf"):
            with self.assertRaisesRegex(ValueError, "coordinate precision"):
                mcp.sculta_section(self.file.name, offset=.0625, format=fmt)
            self.assertEqual(list(self.folder.iterdir()), [self.file])

    def test_section_rejects_contours_distorted_by_export(self):
        # The tetrahedra are representable, but some slice vertices lie
        # between world coordinates spaced 0.125 units apart.
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        cases = [
            ("point", [(1,0,0), (0,1,0), (0,0,1)], faces, .0625),
            ("flipped", [(1,2,0), (2,5,0), (0,0,8)], faces, .5),
            ("enlarged", [(3,0,0), (0,3,0), (0,0,8)], faces, .5),
            ("half area", [(2,0,0), (0,0,8), (7,8,8)], faces[:, ::-1], .5),
            # Two corners merge but the opposite edge doubles in length.
            ("same area", [(1,0,0), (0,0,8), (1,8,8)], faces[:, ::-1], .5),
            ("crossed", [(1,1,0), (0,0,8), (4,11,8)], faces[:, ::-1], .375),
            # All four vertices survive and signed area is unchanged.
            ("folded", [(3,4,0), (0,0,8), (11,14,8)], faces, .5),
        ]
        for name, edges, triangles, z in cases:
            points = np.vstack((np.zeros(3), edges)) * .125 + [-1e15, -1e15, 0]
            self.file.write_bytes(mcp.encode_mesh("obj", points, triangles))
            for fmt in ("svg", "dxf"):
                with self.subTest(case=name, fmt=fmt):
                    with self.assertRaisesRegex(ValueError, "coordinate precision"):
                        mcp.sculta_section(self.file.name, offset=z, format=fmt)
                    self.assertEqual(list(self.folder.iterdir()), [self.file])

    def test_section_keeps_representable_corners_at_coordinate_limit(self):
        from xml.etree import ElementTree
        import ezdxf

        # Each triangulated side adds a midpoint that rounds to a corner.
        # The square itself is exactly representable, even at this scale.
        mesh = mcp.md.Manifold.cube((.125, .125, 1)).to_mesh64()
        for x, fmt in product((-1e15, 1e15-.125), ("svg", "dxf")):
            with self.subTest(x=x, fmt=fmt):
                points = mesh.vert_properties[:, :3] + [x, x, 0]
                self.file.write_bytes(mcp.encode_mesh("obj", points, mesh.tri_verts))
                cut = mcp.sculta_section(self.file.name, offset=.5, format=fmt)
                self.assertEqual((cut.area, cut.perimeter), (.125**2, .5))
                if fmt == "svg":
                    data = ElementTree.parse(cut.path).getroot()[0].attrib["d"]
                    vertices = np.fromstring(data.strip("MZ "), sep=" ").reshape(-1, 2)
                else:
                    line = ezdxf.readfile(cut.path).modelspace().query("POLYLINE")[0]
                    vertices = [(p.x, p.y) for p in line.points()]
                self.assertCountEqual(map(tuple, vertices), product((x, x+.125), repeat=2))

    def test_section_allows_roundoff_on_tilted_facets(self):
        # Rounding can change the sign of a nearly zero turn where a
        # triangulated side meets the plane without changing the contour.
        cylinder = mcp.md.Manifold.cylinder(2, 1, 1, 64, True).rotate((1, 4, 15))
        mesh = cylinder.to_mesh64()
        points = mesh.vert_properties[:, :3] + [1e6, -1e6, 0]
        self.file.write_bytes(mcp.encode_mesh("obj", points, mesh.tri_verts))
        cut = mcp.sculta_section(self.file.name, offset=.25)
        self.assertEqual(cut.contours, 1)
        self.assertAlmostEqual(cut.area, cylinder.slice(.25).area(), places=8)

    def test_simplify_across_unit_scales(self):
        mesh = mcp.md.Manifold.sphere(1, 64).to_mesh64()
        for fmt in ("obj", "stl"):
            path = self.folder / ("sphere." + fmt)
            # Powers of two preserve all input bits in both file formats.
            # The same surface should then give the same edge collapses.
            for radius in (1., 2.**-30, 2.**30):
                with self.subTest(fmt=fmt, radius=radius):
                    data = mcp.encode_mesh(fmt, mesh.vert_properties[:, :3]*radius, mesh.tri_verts)
                    if fmt == "obj" and radius != 1:
                        data += b"v 1e15 0 0\n"  # Unused, outside the solid bounds.
                    path.write_bytes(data)
                    result = mcp.sculta_simplify(path.name, 1000, max_volume_change=.005, format=fmt)
                    self.assertEqual(path.read_bytes(), data)
                    saved = Path(result.path).name
                    points, faces = mcp.analysis_mesh(saved)
                    self.assertEqual(len(faces), 1000)
                    self.assertTrue(mcp.sculta_inspect(saved).solid_check_passed)
                    unit = points / radius
                    self.assertLess(np.max(np.abs(np.linalg.norm(unit, axis=1) - 1)), .006)
                    if radius == 1:
                        expected, indices = unit, faces
                    else:
                        np.testing.assert_array_equal(unit, expected)
                        np.testing.assert_array_equal(faces, indices)

    def test_thin_tetrahedron_inspection_and_repair(self):
        # All coordinates are exact in both OBJ and STL. A long edge can
        # obscure the short base in both a face normal and the volume sum.
        far, short = 2.**40, 2.**-15
        points = np.array([[far, far, 0], [0., 0, 0], [short, 0, 0], [0, 0, 1]])
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        volume = far*short / 6
        slant = (far**2 + (far-short)**2 + (far*short)**2)**.5
        area = (far*short + 2**.5*far + slant + short)/2
        for shift in range(3):
            order = np.roll(faces, shift, axis=1)
            for reverse in (False, True):
                shell = order[:, ::-1] if reverse else order
                self.file.write_bytes(mcp.encode_mesh("obj", points, shell))
                report = mcp.sculta_inspect(self.file.name)
                self.assertEqual(report.degenerate_triangles, 0)
                self.assertEqual(report.volume, None if reverse else volume)
                np.testing.assert_allclose(report.surface_area, area, rtol=1e-14)
                for fmt in ("obj", "stl"):
                    repaired = mcp.sculta_repair(self.file.name, format=fmt)
                    self.assertEqual((repaired.triangles, repaired.added_patch_triangles), (4, 0))
                    self.assertEqual(repaired.volume, volume)
                    saved = mcp.sculta_inspect(Path(repaired.path).name)
                    self.assertEqual(saved.volume, volume)
                    np.testing.assert_allclose(saved.surface_area, area, rtol=1e-14)

    def test_repair_orientation_at_large_offsets(self):
        # These edges are exactly one coordinate step along X. Summing signed
        # volume in world coordinates can give zero for either winding.
        faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
        for x in (-1e15, 1e12):
            side = np.spacing(abs(x))
            points = np.vstack((np.zeros(3), np.eye(3))) * side + [x, 0., 0.]
            for inward, fill in product((True, False), repeat=2):
                with self.subTest(x=x, inward=inward, fill=fill):
                    shell = faces[:, ::-1] if inward else faces
                    if fill:
                        shell = shell[:-1]
                    # An unused point at zero must not influence orientation.
                    data = mcp.encode_mesh("obj", np.vstack((points, np.zeros(3))), shell)
                    self.file.write_bytes(data)
                    # At positive X only the last face contributes volume.
                    # Exercise orientation with that face in a partial batch.
                    with patch.object(mesh_ops, "_FACE_BATCH", 3):
                        result = mcp.sculta_repair(self.file.name, fill_small_holes=fill)
                    self.assertEqual(self.file.read_bytes(), data)
                    self.assertEqual(result.added_patch_triangles, int(fill))
                    saved = Path(result.path).name
                    repaired, _ = mcp.read_model(saved)
                    self.assertCountEqual(map(tuple, repaired), map(tuple, points))
                    report = mcp.sculta_inspect(saved)
                    self.assertTrue(report.solid_check_passed)
                    np.testing.assert_allclose([result.volume, report.volume], side**3 / 6,
                                               rtol=1e-14, atol=0)

    def test_coincident_obj_vertices_keep_distinct_indices(self):
        self.file.write_bytes(b"v -6 1 2\nv -4 1 2\nv -6 4 2\nv -6 4 2\nf 1 2 3\nf 2 1 4\n")
        report = mcp.sculta_inspect(self.file.name, (2, 3, 0))
        self.assertEqual(report.vertices, 4)
        self.assertEqual(report.unused_vertices, 0)
        self.assertEqual(report.bounds_min, [-6, 1, 2])
        self.assertEqual(report.bounds_max, [-4, 4, 2])
        self.assertTrue(report.dimensions_match)

    def test_cancelled_solid_check_is_not_cached_as_invalid(self):
        self.file.write_bytes(triangle(2) + b"f 3 2 1\n")
        cancelled = mcp.md.ManifoldError("Cancelled")
        cancelled.code = mcp.md.Error.Cancelled
        with patch.object(mcp.md, "Manifold", side_effect=cancelled):
            with self.assertRaises(mcp.md.ManifoldError):
                mcp.sculta_inspect(self.file.name)
        self.assertFalse(mcp._inspections)

    def test_line_endings_match_for_streamed_and_cached_models(self):
        for separator in (b"\r", b"\r\n", b"\n"):
            with self.subTest(separator=separator):
                lines = [b"\xef\xbb\xbfv 0 0 0", b"v 2 0 0 # width",
                         b"v 0 1 0", b"f -3 -2 -1"]
                self.file.write_bytes(separator.join(lines))
                points, faces = mcp.analysis_mesh(self.file.name)
                self.assertEqual(faces.tolist(), [[0, 1, 2]])
                self.assertEqual(points.shape, (3, 3))
                self.assertEqual(mcp.sculta_inspect(self.file.name).surface_area, 1)

    def test_only_geometry_is_shared(self):
        other = self.folder / "copy.OBJ"
        other.write_bytes(self.file.read_bytes())
        with patch.object(mcp, "inspect_mesh", wraps=mcp.inspect_mesh) as measure:
            first = mcp.sculta_inspect(self.file.name, (2.25, 1, 0), 0.1)
            self.assertFalse(first.dimensions_match)
            first.issues.clear()
            first.dimensions_xyz[0] = 99
            second = mcp.sculta_inspect(other.name, (2.25, 1, 0), 0.25)
            self.assertTrue(second.dimensions_match)
            self.assertEqual(second.filename, other.name)
            self.assertEqual(second.issues, ["boundary_edges"])
            self.assertEqual(second.deviation_xyz, [-0.25, 0, 0])
            plain = mcp.sculta_inspect(self.file.name)
            self.assertIsNone(plain.dimensions_match)
            self.assertIsNone(plain.deviation_xyz)
            with self.assertRaises(ValueError):
                mcp.sculta_inspect(self.file.name, (-1, 1, 0))
            self.assertEqual(measure.call_count, 1)

    def test_same_size_and_timestamp_do_not_hide_edits(self):
        first = mcp.sculta_inspect(self.file.name)
        stamp = self.file.stat()
        self.file.write_bytes(triangle(5))
        os.utime(self.file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(first.surface_area, 1)
        self.assertEqual(mcp.sculta_inspect(self.file.name).surface_area, 2.5)
        self.file.unlink()
        with self.assertRaises(ValueError):
            mcp.sculta_inspect(self.file.name)

    def test_format_and_validation_still_apply(self):
        mcp.sculta_inspect(self.file.name)
        stl = self.folder / "part.stl"
        stl.write_bytes(self.file.read_bytes())
        with self.assertRaises(ValueError):
            mcp.sculta_inspect(stl.name)
        self.assertEqual(len(mcp._inspections), 1)
        data = mcp.binary_stl([(0, 0, 0), (2, 0, 0), (0, 1, 0)], [[0, 1, 2]], 1)
        stl.write_bytes(data)
        with patch.object(mcp, "read_stl", wraps=mcp.read_stl) as parse:
            self.assertEqual(mcp.sculta_inspect(stl.name).surface_area, 1)
            self.assertEqual(mcp.sculta_inspect(stl.name).triangles, 1)
            self.assertEqual(parse.call_count, 1)
        for invalid in (data[:-1], data + b"x"):
            stl.write_bytes(invalid)
            with self.assertRaises(ValueError):
                mcp.sculta_inspect(stl.name)

    def test_evicts_least_recently_used_report(self):
        with patch.object(mcp, "_INSPECTION_LIMIT", 2), \
                patch.object(mcp, "inspect_mesh", wraps=mcp.inspect_mesh) as measure:
            for width in (1, 2, 1, 3, 1, 2):
                self.file.write_bytes(triangle(width))
                self.assertEqual(mcp.sculta_inspect(self.file.name).dimensions_xyz[0], width)
            self.assertEqual(len(mcp._inspections), 2)
            self.assertEqual(measure.call_count, 4)


if __name__ == "__main__":
    unittest.main()
