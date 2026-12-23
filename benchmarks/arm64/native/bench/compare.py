#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check mesh equality and measure fresh CLI processes writing complete OBJ files."""
from pathlib import Path
import argparse
import hashlib
import itertools
import json
import math
import os
import platform
import random
from statistics import median
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(outputs):
    native, rust = outputs["native"], outputs["rust"]
    result = {"sha256": sha(native), "bytes": native.stat().st_size}
    if "legacy" in outputs:
        result["same_legacy"] = result["sha256"] == sha(outputs["legacy"])
        if not result["same_legacy"]:
            raise ValueError("native OBJ changed compared with original Rattle")
    result["same_rust"] = result["sha256"] == sha(rust)
    worst, vertices, faces, groups, unequal_f32 = 0.0, 0, 0, 0, 0
    with native.open("rb") as a, rust.open("rb") as b:
        for i, (x, y) in enumerate(zip(a, b, strict=True), 1):
            if x.startswith(b"v "):
                if not y.startswith(b"v "):
                    raise ValueError(f"vertex mismatch at line {i}")
                vertices += 1
                if x == y:
                    continue
                vx = tuple(map(float, x.split()[1:]))
                vy = tuple(map(float, y.split()[1:]))
                if len(vx) != 3 or len(vy) != 3:
                    raise ValueError(f"malformed vertex at line {i}")
                unequal_f32 += int(struct.pack("<3f", *vx) != struct.pack("<3f", *vy))
                for p, q in zip(vx, vy):
                    worst = max(worst, abs(p - q))
                    if not math.isclose(p, q, rel_tol=1e-13, abs_tol=1e-13):
                        raise ValueError(f"position mismatch at line {i}")
            elif x != y:
                raise ValueError(f"index, winding, or group mismatch at line {i}")
            elif x.startswith(b"f "):
                faces += 1
            elif x.startswith(b"g "):
                groups += 1
    if min(vertices, faces, groups) < 1:
        raise ValueError("empty mesh")
    result.update(vertices=vertices, faces=faces, groups=groups, max_abs_delta=worst,
                  changed_float32_vertices=unequal_f32)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("rust", type=Path)
    parser.add_argument("--legacy", type=Path)
    parser.add_argument("--meter", type=Path, default=HERE / "meter")
    parser.add_argument("--cpu", type=int, default=None)
    parser.add_argument("--runs", type=int, default=6)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--cases", type=Path, default=HERE / "cases.txt")
    options = parser.parse_args()
    programs = {"native": options.native.resolve(), "rust": options.rust.resolve()}
    if options.legacy:
        programs["legacy"] = options.legacy.resolve()
    meter = options.meter.resolve()
    if options.cpu is not None:
        os.sched_setaffinity(0, {options.cpu})
    cases = {}
    for line in options.cases.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, *arguments = line.split()
            if key in cases:
                raise ValueError(f"repeated case {key}")
            cases[key] = arguments
    order = list(itertools.permutations(programs))
    if options.runs < 2 or options.runs % len(order):
        parser.error(f"--runs must be a positive multiple of {len(order)}")
    report = {
        "hardware": platform.machine(),
        "kernel": platform.release(),
        "cpu": options.cpu,
        "runs": options.runs,
        "command_sha256": {k: sha(p) for k, p in programs.items()},
        "meter_sha256": sha(meter),
        "timing": "CLOCK_MONOTONIC fork + exec + OBJ file write + wait4, page cache warm, no fsync",
        "inputs": cases,
        "measurements": {},
        "validation": {},
        "medians_ms": {},
    }
    samples = report["measurements"]
    rng = random.Random(102)
    with tempfile.TemporaryDirectory() as tmp:
        dest = {k: Path(tmp) / (k + ".obj") for k in programs}
        for r in range(options.runs + 1):
            keys = list(cases)
            rng.shuffle(keys)
            for key in keys:
                case = samples.setdefault(key, {k: [] for k in programs})
                for engine in order[(r - 1) % len(order)]:
                    dest[engine].unlink(missing_ok=True)
                    row = subprocess.check_output([meter, dest[engine], programs[engine],
                                                   *cases[key]], timeout=30)
                    wall, rss, cpu = map(int, row.split())
                    if r:
                        case[engine].append({"wall_ns": wall, "cpu_us": cpu, "rss_kib": rss})
                if not r:
                    report["validation"][key] = check(dest)
                elif any(p.stat().st_size == 0 for p in dest.values()):
                    raise ValueError(f"missing output for {key}")
    print("milliseconds including process launch and OBJ write", *programs)
    for key in cases:
        med = {name: median(v["wall_ns"] for v in series) / 1_000_000
               for name, series in samples[key].items()}
        report["medians_ms"][key] = med
        print(f"{key:17}", *(f"{v:8.3f}" for v in med.values()))
    report["sum_medians_ms"] = {k: sum(med[k] for med in report["medians_ms"].values())
                                for k in programs}
    report["native_faster_cases"] = sum(v["native"] < v["rust"]
                                        for v in report["medians_ms"].values())
    print("sum of case medians", report["sum_medians_ms"])
    print("native faster", report["native_faster_cases"], "/", len(cases))
    options.json.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
