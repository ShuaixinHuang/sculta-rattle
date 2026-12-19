"""Linux: run after make and installing tools/requirements-mcp.txt."""
import argparse
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def worker(path):
    sys.path.insert(0, str(ROOT / "tools"))
    import sculta_mcp as server
    server.OUTPUT = path.parent
    start = time.perf_counter()
    report = server.sculta_inspect(path.name)
    ms = (time.perf_counter()-start)*1000
    if not report.solid_check_passed or report.triangles != 262144:
        raise ValueError(report)
    print(json.dumps([ms, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, report.volume]))


def fixtures(folder):
    sys.path.insert(0, str(ROOT / "tools"))
    import sculta_mcp as server
    vertices, faces, raw = server.geometry("torus",8,2,512,256)
    (folder/"grid.obj").write_bytes(raw)
    (folder/"grid.stl").write_bytes(server.binary_stl(vertices,faces,262144))


def run(folder, parallel):
    paths = [folder/"grid.stl",folder/"grid.obj"]
    # Generate fixtures in a child so the parent does not inflate worker RSS.
    subprocess.run([sys.executable,__file__,"--fixtures",str(folder)],check=True)
    volumes = {}
    for path in paths:
        samples = [json.loads(subprocess.check_output(
            [sys.executable,__file__,"--worker",str(path)], timeout=90)) for _ in range(3)]
        ms, rss, volume = map(statistics.median,zip(*samples))
        volumes[path] = volume
        print(path.name, samples, f"median {ms:.2f} ms, {rss:.2f} MiB")
    if parallel:
        jobs = [(p,subprocess.Popen([sys.executable,__file__,"--worker",str(p)],
                                    stdout=subprocess.PIPE)) for p in paths*2]
        try:
            for path, job in jobs:
                data,_ = job.communicate(timeout=90)
                if job.returncode or json.loads(data)[2] != volumes[path]:
                    raise ValueError(f"Concurrent inspection failed for {path}")
            print("Four-process inspection passed")
        finally:
            for _,job in jobs:
                if job.poll() is None:
                    job.kill()
                job.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parallel",action="store_true")
    parser.add_argument("--worker",type=Path,help=argparse.SUPPRESS)
    parser.add_argument("--fixtures",type=Path,help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
    elif args.fixtures:
        fixtures(args.fixtures)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp),args.parallel)
