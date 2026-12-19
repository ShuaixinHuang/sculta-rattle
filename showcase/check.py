"""Check the exported objects independently of the display transforms."""
from collections import Counter
from pathlib import Path
import numpy as np
from models import models

def validate(path):
    lines = path.read_text().splitlines()
    vertices = np.array([s.split()[1:] for s in lines if s.startswith("v ")], float)
    faces = np.array([s.split()[1:] for s in lines if s.startswith("f ")], int) - 1
    count = sum(s.startswith("o ") for s in lines)
    assert vertices.shape == (8 * count, 3) and np.isfinite(vertices).all()
    assert faces.shape == (6 * count, 4)
    assert np.all(faces // 8 == np.arange(count).repeat(6)[:, None])
    edges = Counter((a,b) for face in faces for a,b in zip(face, np.roll(face,-1)))
    assert len(edges) == count * 24
    assert all(edges[b,a] == 1 for a,b in edges)
    centers = vertices.reshape(-1,8,3).mean(axis=1).repeat(6,axis=0)
    a,b,c,d = vertices[faces].transpose(1,0,2)
    for p,q in [(b,c),(c,d)]:
        assert (((np.cross(p-a,q-a)) * (a-centers)).sum(axis=1)>0).all()
    return count

if __name__ == "__main__":
    for vertices, _, name in models:
        n = validate(Path("build", name+".obj"))
        assert n == len(vertices) and n >= 350
        print(name, n, "closed components,", n*6, "outward quads")

    from motion import pose
    for k, (vertices, _, name) in enumerate(models):
        rest = np.linalg.norm(vertices - vertices[:, :1], axis=2)
        for u in (0, .25, .5, .75, 1):
            moved = pose(vertices, k, k, u)
            np.testing.assert_allclose(np.linalg.norm(moved - moved[:, :1], axis=2),
                                       rest, atol=1e-10)
            if u == (0 if k==4 else .5):
                assert np.max(np.abs(moved - vertices)) > 1
                assert np.any(np.all(moved == vertices, axis=(1,2)))
        print(name, "motion checks passed")

    from models import rigs
    hand = models[3][0]
    opened = pose(hand, 3, 1, 0)
    closed = pose(hand, 3, 1, .5)
    assert set(rigs[3]) == set(range(-1, 14))
    for joint in range(14):
        selected = rigs[3] == joint
        assert np.linalg.norm(closed[selected] - opened[selected]) > .1
    np.testing.assert_allclose(opened[rigs[3] < 0], closed[rigs[3] < 0])
    print("All 14 finger segments move with a stable palm")

    # The penultimate component on each distal link is the fingertip cap.
    def cap(t, joint):
        return pose(hand, 3, 1, t)[rigs[3] == joint][-2].mean(axis=0)
    assert np.linalg.norm(cap(.55, 5) - cap(.55, 13)) < .65
    assert np.linalg.norm(cap(.65, 5) - cap(.65, 13)) > 2
    assert cap(.55, 5)[2] - cap(.65, 5)[2] > 1.2
    print("Snap check passed: pinch, release and middle finger travel")
