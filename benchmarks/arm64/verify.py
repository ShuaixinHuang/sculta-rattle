#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the two distributions and replay timing summaries without executing binaries."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile
import subprocess
from io import BytesIO

HERE = Path(__file__).resolve().parent
REV = "dab418fe0ffa6e758d25d93be72cea60c2129867"


def original(path):
    return subprocess.check_output(["git", "-C", str(HERE), "show", f"{REV}:{path}"])


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(data):
    return sha256(data).hexdigest()


def manifest(data):
    return {name: sha for sha, name in
            (line.split("  ", 1) for line in data.decode().splitlines())}


def read_kit(name, review_dir):
    filename = name + ".tar.gz"
    payload = original("downloads/arm64/" + filename)
    expected = manifest(original("downloads/arm64/SHA256SUMS"))
    require(digest(payload) == expected[filename], filename)
    data = {}
    with tarfile.open(fileobj=BytesIO(payload), mode="r|gz") as kit:
        for entry in kit:
            if entry.isdir():
                continue
            require(entry.isfile() and entry.name.startswith(name + "/"), entry.name)
            key = entry.name[len(name) + 1:]
            require(key not in data, key)
            data[key] = kit.extractfile(entry).read()
    hashes = manifest(data.pop("SHA256SUMS"))
    require({k: digest(v) for k, v in data.items()} == hashes, name + " manifest")
    prefix = f"benchmarks/arm64/{review_dir}/"
    paths = subprocess.check_output(["git", "-C", str(HERE.parents[1]), "ls-tree",
                                     "-rz", "--name-only", REV, "--", prefix])
    require(paths, prefix)
    for path in paths.decode().split("\0")[:-1]:
        require(original(path) == data[path.removeprefix(prefix)], path)
    return data


def check_cli(cli, watch):
    exe = cli["build/sculta-rattle-native"]
    require(exe == watch["bin/sculta-rattle-native"], "native executable")
    require(cli["src/main.rt"] == watch["upstream/arm64-fast.rt"], "native source")
    require(cli["original/main.rt"] == watch["upstream/rust-compat.rt"], "control source")
    stats = json.loads(cli["bench/results.json"])
    require(digest(exe) == stats["command_sha256"]["native"], "native benchmark")
    require(digest(watch["bin/sculta-rattle"]) == stats["command_sha256"]["rust"], "Rust control")
    require(digest(cli["bench/meter"]) == stats["meter_sha256"], "timer")
    print("Native SHA-256", digest(exe))
    cases = stats["inputs"]
    for engine in ("rust", "native", "legacy"):
        total = 0
        for case in cases:
            rows = stats["measurements"][case][engine]
            require(len(rows) == stats["runs"], case)
            ms = median(row["wall_ns"] for row in rows) / 1e6
            require(ms == stats["medians_ms"][case][engine], case)
            total += ms
        require(abs(total - stats["sum_medians_ms"][engine]) < 1e-9, engine)
        print(f"{engine:8} {len(cases)} OBJ cases, sum of medians {total:.3f} ms")


def check_watch(watch, variant):
    prefix = f"evidence/{variant}/results/"
    config = json.loads(watch[prefix + "settings.json"])
    rows = json.loads(watch[prefix + "measurements.json"])
    summary = json.loads(watch[prefix + "summary.json"])
    require(digest(watch["bin/batch"]) == config["batch_sha256"], "batch")
    require(len(rows) == config["measured_runs"], variant)
    commands = 0
    for engine in ("rust", "rattle"):
        versions = config["engines"][engine]
        cli = "sculta-rattle" + ("-native" if engine == "rattle" else "")
        folder = "variant/bin/" if variant == "cached" else "bin/"
        require(digest(watch["bin/" + cli]) == versions["sculta"], cli)
        require(digest(watch[folder + "meridian-" + engine]) == versions["profiles"], engine)
        for level in config["levels"]:
            group = [r for r in rows if r["engine"] == engine and r["level"] == level]
            require(sorted(r["round"] for r in group) == list(range(1, config["rounds"] + 1)), level)
            for row in group:
                require(row["binary_sha256"] == versions, level)
                run = json.loads(watch[prefix + f"{level}-{engine}-{row['round']}.json"])
                raw = run.pop("raw")
                require(run == row and raw["sha256"] == versions, level)
                require(raw["batch_wall_ns"] / 1e6 == row["geometry_ms"], level)
                commands += len(raw["rows"])
            geo, full = (median(r[k] for r in group) for k in ("geometry_ms", "full_ms"))
            result = summary[level][engine]
            require(geo == result["geometry_ms"]["median"], level)
            require(full == result["full_ms"]["median"], level)
            print(f"{variant:9} {level:7} {engine:7} geometry {geo:.3f} ms, total {full:.3f} ms")
    require(commands == config["commands"], "command count")
    print(f"{len(rows)} measured builds, {commands} geometry commands")


if __name__ == "__main__":
    native = read_kit("sculta-rattle-native-0.20.0", "native")
    meridian = read_kit("Meridian-01-kit", "meridian")
    check_cli(native, meridian)
    for version in ("baseline", "cached"):
        check_watch(meridian, version)
