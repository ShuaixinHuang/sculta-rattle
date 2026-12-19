import math
import random
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

BIN = sys.argv.pop(1)


def run(*args):
    return subprocess.run([BIN, *map(str, args)], text=True, capture_output=True, timeout=5)


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return y*k-z*j, z*i-x*k, x*j-y*i


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


class Geometry(unittest.TestCase):
    def check_solid(self, args, x, y, u, v, h):
        result = run(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        vertices, faces, labels = [], [], []
        for line in result.stdout.splitlines():
            tag, *fields = line.split()
            if tag == "v":
                self.assertEqual(len(fields), 3)
                vertices.append(tuple(map(float, fields)))
            elif tag == "g":
                labels.append(fields[0])
            else:
                self.assertEqual(tag, "f")
                faces.append([int(i)-1 for i in fields])
        self.assertEqual(labels, ["top", "bottom", "front", "back", "left", "right"])
        self.assertEqual(len(faces), 6)
        self.assertEqual(len(vertices), 8)
        expected = {(sx*w/2, sy*d/2, z) for w, d, z in [(x, y, -h/2), (u, v, h/2)]
                    for sx in [-1, 1] for sy in [-1, 1]}
        self.assertEqual(set(vertices), expected)
        edges = Counter()
        volume = 0
        for face in faces:
            self.assertEqual(len(face), 4)
            self.assertEqual(len(set(face)), 4)
            self.assertTrue(all(0 <= i < 8 for i in face))
            edges.update(zip(face, face[1:] + face[:1]))
            a, b, c, d = [vertices[i] for i in face]
            for p, q in [(b, c), (c, d)]:
                signed = dot(a, cross(sub(p, a), sub(q, a)))
                self.assertGreater(signed, 0)
                volume += signed / 6
        self.assertEqual(len(edges), 24)
        for (a, b), count in edges.items():
            self.assertEqual((count, edges[b, a]), (1, 1))
        exact = h * (2*x*y + x*v + u*y + 2*u*v) / 6
        self.assertTrue(math.isclose(volume, exact, rel_tol=1e-11))

    def test_examples(self):
        for args in [("box", 40, 24, 12), ("frustum", 40, 30, 16, 10, 20)]:
            self.assertEqual(run(*args).stdout, Path("examples", args[0]+".obj").read_text())

    def test_box(self):
        self.check_solid(("box", 40, 24, 12), 40, 24, 40, 24, 12)

    def test_varied_frusta(self):
        rng = random.Random(42)
        for _ in range(50):
            dims = [rng.randint(1, 1000) / 8 for _ in range(5)]
            self.check_solid(["frustum", *dims], *dims)

    def test_invalid(self):
        for args in [[], ["sphere", 1], ["box", 1, 2], ["box", 1, 2, 3, 4],
                     ["frustum", 1, 1, 0, 1, 1]] + [
                         ["box", 1, x, 2] for x in ["0", "-1", "nan", "inf", "1e-9", "abc"]]:
            result = run(*args)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn("Usage", result.stderr)


if __name__ == "__main__":
    unittest.main()
