"""Hold Lean runtime threads fixed. Change active draft lanes without re-importing."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from pool_scaling import Probe, digest, freeze, usage, workload


def trial(args, root):
    scripts = root/".driver"
    revision = freeze(scripts, args.revision)
    sys.path.insert(0, str(scripts))
    import auto_prove
    version = subprocess.check_output(["lean","--version"], text=True).strip()
    (root/"lean-toolchain").write_text("leanprover/lean4:v" + version.split()[2].strip(","))
    (root/"lakefile.toml").write_text('name = "Scale"\n[[lean_lib]]\nname = "Targets"\n')
    plan, source = workload(root, args.blocks)
    (root/"Targets.lean").write_text(source)
    subprocess.run(["lake","build","Targets"], cwd=root, check=True)
    report = dict(revision=revision, lean=version, native_threads=args.threads,
                  blocks=args.blocks, statement_sha256=digest(source), tasks=len(plan["tasks"]),
                  model_cost_usd=0, input_tokens=0, output_tokens=0, llm_calls=0, runs=[])
    order = [2]  # Prime all dependency contexts with one independently checked generation.
    for i in range(args.pairs):
        order.extend([1, args.threads] if i % 2 == 0 else [args.threads, 1])
    probe = Probe()
    fresh = auto_prove.independent
    def measure(*a, **kw):
        probe.sample()
        measure.counts = probe.counts()
        probe.phase = "independent"
        return fresh(*a, **kw)
    auto_prove.independent = measure
    probe.thread.start()
    start = time.perf_counter()
    cpu = usage()
    try:
        with auto_prove.DraftPool() as pool:
            for i, lanes in enumerate(order):
                probe.phase, probe.maxima = "search", {}
                probe.sample()
                prev = probe.counts()
                out = auto_prove.execute(plan, workers=lanes, quick=True, backend="shared",
                                         pool=pool, lean_threads=args.threads)
                metrics = out["pool"]
                if len(out["axioms"]) != len(plan["tasks"]):
                    raise RuntimeError("A task failed its independent check")
                proof = digest(out["assembly"])
                report.setdefault("assembly_sha256", proof)
                if proof != report["assembly_sha256"]:
                    raise RuntimeError("Generated assembly changed during crossover")
                if metrics["threads"] != args.threads or metrics["workers"] != lanes or metrics["starts"] != int(i == 0):
                    raise RuntimeError("Resource pressure precluded a fixed, single-runtime comparison")
                delta = {k:v-prev[k] for k,v in measure.counts.items()}
                report["runs"].append(dict(prime=i==0, metrics=metrics, solved=len(out["axioms"]),
                                           sampled_search=delta, peaks=probe.maxima))
                print(lanes, metrics["search_s"], metrics["independent_s"], flush=True)
                report.update(last_assembly=out["assembly"], last_axioms=out["axioms"])
                tmp = args.output.with_suffix(".tmp")
                tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")
                tmp.replace(args.output)
    finally:
        probe.stop.set()
        probe.thread.join()
        auto_prove.independent = fresh
    report.update(cpu_s=usage()-cpu, elapsed_s=time.perf_counter()-start)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--threads", type=int, default=4, choices=(2,4,8))
    parser.add_argument("--pairs", type=int, default=2, choices=range(1,11))
    parser.add_argument("--blocks", type=int, default=2, choices=range(1,11))
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output")
    with tempfile.TemporaryDirectory() as tmp:
        trial(args, Path(tmp))
