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


class STLExportTest(unittest.TestCase):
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
        data = mcp.encode_mesh("stl", mcp.stl_points(points), faces)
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

    def test_collinear_only_after_rounding(self):
        points = [(0, 0, 0), (1, 1, 0), (2, 2.00000001, 0)]
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            mcp.binary_stl(points, [[0, 1, 2]], 1)


if __name__ == "__main__":
    unittest.main()
