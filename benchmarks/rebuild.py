"""Replay dashboard generation on a disposable checkout. Never runs proof generation."""
import argparse
import contextlib
import hashlib
import importlib
import io
import json
from pathlib import Path
import statistics
import sys
import time


def measure(project, runs):
    atlas = importlib.import_module("atlas")
    def state():
        return {str(f.relative_to(project)): (f.stat().st_mtime_ns, hashlib.sha256(f.read_bytes()).hexdigest())
                for f in (project/"dist").rglob("*") if f.is_file()}
    results = []
    for i in range(runs+1):
        previous = state()
        t = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            atlas.build(project)
        duration = time.perf_counter()-t
        after = state()
        if i:
            if {k: v[1] for k,v in previous.items()} != {k: v[1] for k,v in after.items()}:
                raise RuntimeError("Rebuild changed output bytes")
            results.append(dict(seconds=duration, files=len(after),
                                rewritten=sum(previous[k][0] != v[0] for k,v in after.items())))
    return dict(runs=results, median_s=statistics.median(r["seconds"] for r in results),
                tree=hashlib.sha256(json.dumps({k:v[1] for k,v in after.items()},sort_keys=True).encode()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("repo", type=Path)
    cli.add_argument("project", type=Path)
    cli.add_argument("--runs", type=int, default=5)
    args = cli.parse_args()
    sys.path.insert(0, str(args.repo.resolve()/"build-proof-atlas/scripts"))
    print(json.dumps(measure(args.project.resolve(), args.runs), indent=2))
