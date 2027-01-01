"""Check binary STL layout and float32 precision without building the CLI."""
# SPDX-License-Identifier: GPL-3.0-or-later
import math
from pathlib import Path
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sculta_mcp as mcp


def record(a, b, c):
    """Reference scalar implementation, independent of the NumPy record layout."""
    x, y, z = (q-p for p, q in zip(a, b))
    u, v, w = (q-p for p, q in zip(a, c))
    normal = (y*w-z*v, z*u-x*w, x*v-y*u)
    length = math.hypot(*normal)
    return struct.pack("<12fH", *(t/length for t in normal), *a, *b, *c, 0)


class STLImportTest(unittest.TestCase):
    def check_import(self, corners):
        # Build records independently of the exporter. All fixture coordinates
        # are exactly representable as float32, including the adjacent values.
        count = len(corners) // 3
        raw = bytearray(80) + struct.pack("<I", count)
        for i in range(count):
            a, b, c = corners[3*i:3*i+3]
            raw.extend(struct.pack("<12x9fH", *a, *b, *c, i))
        index = {}
        ids = [index.setdefault(point, len(index)) for point in corners]
        vertices, faces = mcp.read_stl(raw, count)
        self.assertEqual(vertices.dtype, np.float64)
        self.assertEqual(faces.dtype, np.int64)
        self.assertTrue(vertices.flags.c_contiguous and faces.flags.c_contiguous)
        np.testing.assert_array_equal(vertices, list(index))
        np.testing.assert_array_equal(faces, np.array(ids).reshape(count, 3))
        self.assertFalse(np.signbit(vertices[vertices == 0]).any())

    def test_first_seen_order_and_exact_triples(self):
        self.check_import([(1, -0., 4), (-1, 0, 4), (1, 0, 3),
                           (1, 2, 4), (1, 0, 4), (1 + 2**-23, 0, 4),
                           (1, -0., 3), (-1, 0, 4), (1, 2, 4)])

    def test_all_unique_and_single_vertex(self):
        self.check_import([(i % 3, -i, i % 7) for i in range(3*257)])
        self.check_import([(-0., -2, 1)] * (3*257))

    def test_distinct_positions_in_one_bucket(self):
        # These XY bit patterns cancel the mixed Z bits. All three triples
        # have the same key, and repeats of each must keep their first ID.
        xy = np.array([0x42B837D1B5800000, 0x8312F9C735800000], dtype=np.uint64)
        a, b = xy.view(np.float32).reshape(2, 2)
        p, q, r = (0., -0., 0.), (*a, -1.), (*b, 1.)
        self.check_import([p, q, r])
        self.check_import([q, p, r, r, q, (0., 0., -0.), p, r, q] * 257)

    def test_shuffled_corners_preserve_first_seen_order(self):
        # Exercise many small buckets with repeated positions, adjacent
        # float32 values and the final corner introducing a new vertex.
        rng = np.random.default_rng(817)
        points = [(i % 32, i // 32, 1. + i*2**-23) for i in range(2048)]
        corners = [points[i] for i in rng.integers(len(points), size=3*4097-1)]
        self.check_import(corners + [(0., 0., 1. + 2**-23)])


class STLExportTest(unittest.TestCase):
    def test_distant_first_corner_preserves_normals_and_winding(self):
        points = [(2.**40, 2.**40, 0.), (0., 0., 0.), (2.**-15, 0., 0.)]
        faces = [[0, 1, 2], [1, 2, 0], [2, 0, 1]]
        for order, sign in ((faces, 1), ([f[::-1] for f in faces], -1)):
            data = mcp.binary_stl(points, order, 3)
            for i, face in enumerate(order):
                values = struct.unpack_from("<12f", data, 84+50*i)
                self.assertEqual(values[:3], (0., 0., sign))
                self.assertEqual(values[3:], tuple(x for j in face for x in points[j]))

        # The orientation check also needs the pre-rounding normal.
        close = [(10., 10., 0.), (0., 0., 0.), (1e-8, 1.0000001e-8, 0.)]
        data = mcp.binary_stl(close, faces, 3)
        for i in range(3):
            self.assertEqual(struct.unpack_from("<3f", data, 84+50*i), (0., 0., -1.))

    def test_mixed_faces_and_rounded_normals(self):
        points = [(-0.0, 0, 0), (1.1, 0, 0), (1.1, 2, 0), (0, 2, 0), (1, 1, 0.75)]
        faces = [[0, 1, 2, 3], [2, 1, 4]]
        a, b, c, d, e = np.asarray(points, dtype=np.float32).tolist()
        expected = (bytes(80) + struct.pack("<I", 3) + record(a, b, c)
                    + record(a, c, d) + record(c, b, e))
        self.assertEqual(mcp.binary_stl(points, faces, 3), expected)
        with self.assertRaisesRegex(ValueError, "count"):
            mcp.binary_stl(points, faces, 4)

    def test_many_triangles_and_partial_final_batch(self):
        # Offset enough that rounding changes a slope, without merging vertices.
        points = np.array([[1e6, 0, 0], [1e6 + 0.1, 1, 0], [1e6 + 0.2, 0, 1]])
        a, b, c = np.asarray(points, dtype=np.float32).tolist()
        count = 32769
        faces = np.tile([0, 1, 2], (count, 1))
        faces[-1] = [2, 1, 0]
        data = mcp.encode_mesh("stl", points, faces, rounded=mcp.stl_points(points))
        expected = bytes(80) + struct.pack("<I", count) + record(a, b, c)*(count-1) + record(c, b, a)
        self.assertEqual(data, expected)
        vertices, triangles = mcp.read_stl(data, count)
        np.testing.assert_array_equal(vertices, [a, b, c])
        np.testing.assert_array_equal(triangles, faces)
        faces[-1] = [0, 0, 1]
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            mcp.binary_stl(points, faces, count)

    def test_signed_zero_and_input_ownership(self):
        points = np.array([[-0., 1, 2], [0., 2, 3]], dtype=np.float32)
        points.setflags(write=False)
        rounded = mcp.stl_points(points)
        self.assertTrue(np.signbit(rounded[0, 0]))
        self.assertEqual(rounded.dtype, np.float64)
        self.assertFalse(np.shares_memory(points, rounded))
        for invalid in ([[-0., 1, 2], [0., 1, 2]], [[1e8, 0, 0], [1e8+1, 0, 0]],
                        [[1e40, 0, 0]], [[math.nan, 0, 0]]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "precision"):
                mcp.stl_points(invalid)

    def test_distinct_coordinates_with_the_same_sort_key(self):
        # This XY bit pattern cancels the mixed bits of Z=-1, giving the
        # same 64-bit key as the origin. Only the full triples decide equality.
        xy = np.array([0x42B837D1B5800000], dtype=np.uint64).view(np.float32)
        points = np.array([[0., -0., 0.], [*xy, -1.], [0., 1., 0.]], dtype=np.float32)
        points.setflags(write=False)
        self.assertEqual(mcp.stl_points(points).tobytes(), points.astype(np.float64).tobytes())
        for repeated in ([0., 0., -0.], [*xy, -1.]):
            with self.assertRaisesRegex(ValueError, "precision"):
                mcp.stl_points(np.vstack((points, repeated)))

    def test_large_grid_with_an_isolated_rounding_collision(self):
        # Many vertices share two coordinates. Keep adjacent float32 values
        # distinct, then introduce just one duplicate across the entire grid.
        points = np.indices((129, 129, 2), dtype=np.float64).reshape(3, -1).T
        points[:, 2] += 2**23
        rounded = mcp.stl_points(points)
        self.assertTrue(rounded.flags.c_contiguous)
        np.testing.assert_array_equal(rounded, points)
        points[-1] = points[0] + [0, 0, .25]
        with self.assertRaisesRegex(ValueError, "precision"):
            mcp.stl_points(points)

    def test_collinear_only_after_rounding(self):
        points = [(0, 0, 0), (1, 1, 0), (2, 2.00000001, 0)]
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            mcp.binary_stl(points, [[0, 1, 2]], 1)

    def test_flip_without_merged_or_collinear_vertices(self):
        # At Y=1e7 the float32 grid is one unit wide. The third corner
        # moves across the first edge, changing the signed double area
        # from +0.4 to -2. Reversing the input winding must also fail.
        local = np.array([[0, 0, 0], [4, 2.6, 0], [2, 1.4, 0]])
        # Subnormals have constant spacing even close to the origin.
        for points in (local + [0, 1e7, 0], local * 2.**-149):
            for face in ([0, 1, 2], [2, 1, 0]):
                with self.assertRaisesRegex(ValueError, "orientation"):
                    mcp.binary_stl(points, [face], 1)
        self.assertEqual(len(mcp.binary_stl(local, [[0, 1, 2]], 1)), 134)

    def test_flip_in_last_triangle_of_a_quad_fan(self):
        points = [(0, 1e7, 0), (4, 1e7, 0), (4, 1e7+2.6, 0), (2, 1e7+1.4, 0)]
        with self.assertRaisesRegex(ValueError, "STL precision"):
            mcp.binary_stl(points, [[0, 1, 2, 3]], 2)

    def test_perpendicular_normal_in_a_mixed_final_batch(self):
        # The first faces are too large to flip. Only the last one needs
        # checking. Its original horizontal normal becomes vertical.
        points = np.array([[0, 0, 0], [1e6, 0, 0], [0, 1e6, 0],
                           [0, 1e7, 1e7], [4, 1e7+.75, 1e7], [2, 1e7+.375, 1e7+.25]])
        faces = np.tile([0, 1, 2], (16386, 1))
        faces[-1] = [3, 4, 5]
        with self.assertRaisesRegex(ValueError, "orientation"):
            mcp.encode_mesh("stl", points, faces, rounded=mcp.stl_points(points))


if __name__ == "__main__":
    unittest.main()
