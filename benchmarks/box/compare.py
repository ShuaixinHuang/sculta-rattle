"""Recompute published box results or time two compatible Sculta CLIs."""
import argparse
import csv
import io
import math
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns

CASES = {"box": "40 24 12", "frustum": "40 30 16 10 20"}


def report(test, baseline, candidate):
    a, b = median(baseline), median(candidate)
    wins = sum(y < x for x, y in zip(baseline, candidate, strict=True))
    print(f"{test}: {a:.4f} -> {b:.4f} ms, {a/b:.2f}x, "
          f"time change {100*(b/a-1):+.1f}%, faster {wins}/{len(baseline)}")


def historical(path):
    print("Historical rustc kernels: forma -> port (ratio of medians)")
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    for test in ("geometry", "memory", "file"):
        groups = {"forma": {}, "port": {}}
        for row in rows:
            if row["test"] != test:
                continue
            group = groups[row["variant"]]
            index, ms = int(row["round"]), float(row["ms"])
            if index in group or not math.isfinite(ms) or ms <= 0:
                raise ValueError(f"{test}: duplicate round or invalid timing at {index}")
            group[index] = (int(row["objects"]), int(row["bytes"]), ms)
        rounds = range(1, 11)
        if any(set(group) != set(rounds) for group in groups.values()):
            raise ValueError(f"{test}: expected ten paired rounds")
        if len({v[:2] for group in groups.values() for v in group.values()}) != 1:
            raise ValueError(f"{test}: inconsistent workload or output size")
        report(test, *[[group[i][2] for i in rounds] for group in groups.values()])


def measure(programs, rounds, stream):
    writer = csv.writer(stream)
    writer.writerow(["test", "variant", "round", "objects", "ms", "bytes"])
    for test, dimensions in CASES.items():
        samples = [[], []]
        reference = None
        for index in range(rounds + 1):
            for side in ((0, 1) if index % 2 else (1, 0)):
                command = [programs[side], test, *dimensions.split()]
                start = perf_counter_ns()
                obj = subprocess.check_output(command, timeout=60)
                ms = (perf_counter_ns() - start) / 1e6
                if reference is None:
                    lines = obj.splitlines()
                    if not all(any(line.startswith(tag) for line in lines)
                               for tag in (b"v ", b"f ")):
                        raise ValueError(f"{test}: missing OBJ vertices or faces")
                    reference = obj
                if obj != reference:
                    raise ValueError(f"{test}: OBJ mismatch at round {index}, {command[0]}")
                if index:
                    samples[side].append(ms)
                    writer.writerow([test, ("baseline", "candidate")[side], index, 1, ms, len(obj)])
        report(test, *samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", nargs=2, metavar=("BASELINE", "CANDIDATE"))
    parser.add_argument("--rounds", type=int, default=100)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.cli is None and args.out is None:
        historical(Path(__file__).with_name("raw.csv"))
    elif not args.cli or not args.out or args.rounds < 1:
        parser.error("provide --cli BASELINE CANDIDATE, --out NEW.csv and positive rounds")
    else:
        print("End-to-end CLI (includes process startup):", *args.cli, sep=" ")
        if args.out.exists():
            parser.error("choose a new output path")
        buffer = io.StringIO()
        measure(args.cli, args.rounds, buffer)
        with args.out.open("x", newline="") as stream:
            stream.write(buffer.getvalue())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"Benchmark failed: {error}")
