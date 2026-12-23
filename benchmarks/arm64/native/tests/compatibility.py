#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check native CLI output, diagnostics and stack/heap boundaries against a reference."""
from pathlib import Path
import math
import subprocess
import sys


def examples():
    yield ["--version"]
    yield ["box", "40", "24", "12"]
    yield ["cylinder", "5", "10", "6"]
    yield ["cone", "-0.0", "5.5", "10", "@0.015"]
    yield ["box", "1e-8", "999999999999999", "+4.5"]
    yield ["frustum", "4.2", "0.20", "0.0000001234567", "1e20", "0.003"]
    yield ["torus", "93.55", "2.25", "17", "14"]
    for radius in ("0", "1e-10", "1e-9", "2e-9"):
        yield ["cone", radius, "5", "10", "8"]
        yield ["cone", "5", radius, "10", "8"]
    for n in (127, 128, 129):
        yield ["pipe", "7", "3", "1", str(n)]
    for n in (63, 64, 65, 66):
        yield ["sphere", "3", "9", str(n)]
    for n in (13, 14, 15, 16, 17):
        polygon = [str(w) for i in range(n) for w in
                   (math.cos(math.tau*i/n), math.sin(math.tau*i/n))]
        yield ["extrude", "4", *polygon]
    for n in (7, 8, 9):
        stations = [str(c) for z in range(n) for c in (z / 5, z / 6, z)]
        yield ["sweep", "0", "0", "1", "0", "0", "1", "--", *stations]
    # Invalid Z, non-convexity, conflicting radius, budget, tolerance and UTF-8.
    yield ["sweep", "0", "0", "1", "0", "0", "1", "--", "0", "0", "5", "0", "0", "1"]
    yield ["extrude", "1", "0", "0", "2", "1", "2", "0", "0", "2"]
    yield ["pipe", "3", "5", "2", "15"]
    yield ["torus", "1", "1", "8", "8"]
    yield ["torus", "2", "1", "4096", "4096"]
    yield ["cyl", "1", "1", "@1e-120"]
    for invalid in ("", "-", "..", "nan", "0", "-0", "2.bad", "1.2.3", b"\xff"):
        yield ["box", "2", "3", invalid]


def result(exe, argv):
    run = subprocess.run([exe, *argv], capture_output=True, timeout=12)
    return run.returncode, run.stdout, run.stderr


if __name__ == "__main__":
    reference, native = map(lambda x: Path(x).resolve(), sys.argv[1:])
    for count, case in enumerate(examples(), 1):
        a, b = result(reference, case), result(native, case)
        if a != b:
            raise SystemExit(f"case {count} {case[:9]}: reference {(a[0],a[2][:250])}, "
                             f"native {(b[0],b[2][:250])}")
    print(f"{count} native cases agree on stdout, stderr and exit status")
