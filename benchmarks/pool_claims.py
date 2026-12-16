"""Use all locked development fragments in a single pool. No prior Lean proof enters the package."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

import claims
from claims.check import readings, READINGS_LOCK
from pool_scaling import ROOT, digest, usage, Probe
sys.path.insert(0, str(ROOT/"build-proof-atlas/scripts"))
from auto_prove import execute, independent
from pool import DraftPool
from semantic_retrieval import file_hash

PARENT = "tina_monotone"
DEPS = ["tina_factor", "tina_product"]


def run(root, args):
    source = "import Std\n"
    tasks = {}
    for i, (cid, binders, prop) in enumerate(claims.cases()):
        expected = f"target{i}"
        typ = f"∀ {binders}, {prop}"
        source += f"def {expected} : Prop := {typ}\n"
        tasks[cid] = dict(expected=expected, name=f"result{i}", module="Targets", package=str(root),
                          hint=typ, lock=digest(typ), deps=DEPS if cid == PARENT else [],
                          path=2 if cid in DEPS else 1)
    plan = dict(tasks=tasks, waves=[[k for k in tasks if k != PARENT], [PARENT]])
    (root/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
    (root/"lakefile.toml").write_text('name = "DAG"\n[[lean_lib]]\nname = "Targets"\n')
    (root/"Targets.lean").write_text(source)
    subprocess.run(["lake", "build", "Targets"], cwd=root, check=True)
    report = dict(inputs=claims.LOCK, readings=READINGS_LOCK, source=digest(source), runs=[],
                  index=file_hash(args.index) if args.index else None,
                  version=subprocess.check_output(["lean","--version"], text=True).strip(),
                  files={p.name:digest(p.read_text()) for p in Path(sys.path[0]).glob("*")
                         if p.suffix in {".py", ".lean"}}, assemblies={}, llm_calls=0,
                  input_tokens=0, output_tokens=0, model_cost_usd=0, interventions=0)
    probe = Probe()
    probe.thread.start()
    cpu = usage()
    start = time.perf_counter()
    try:
        with DraftPool() as pool:
            # Warm-up is also fully checked and retained. Rotate the starting arm.
            for i in range(-1,args.repeats):
                for lanes in ([2] if i < 0 else args.lanes[i:]+args.lanes[:i]):
                    probe.maxima = {}
                    probe.phase = "whole"
                    begin = time.perf_counter()
                    out = execute(plan, workers=lanes, index=args.index, pool=pool, batched=True,
                                  backend="shared", lean_threads=max(args.lanes))
                    elapsed = time.perf_counter()-begin
                    if out["pool"]["workers"] != lanes or out["pool"]["starts"] != int(i<0):
                        raise RuntimeError("Unexpected worker clamp or environment restart")
                    solved = [cid for cid,t in tasks.items() if t["name"] in out["axioms"]]
                    reference = readings()
                    check = independent(root, out["assembly"], [(tasks[k]["name"],reference[k]) for k in solved])
                    if check != out["axioms"]:
                        raise RuntimeError("Changed transitive axioms")
                    total = time.perf_counter()-begin
                    key = digest(out["assembly"])
                    report["assemblies"][key] = dict(source=out["assembly"], axioms=check, solved=solved)
                    report["runs"].append(dict(repeat=i, lanes=lanes, metrics=out["pool"], assembly=key,
                                               checked=len(check), parent=PARENT in solved,
                                               errors=[k for k,v in out["results"].items() if v.get("error")],
                                               through_fresh_s=elapsed, through_reference_s=total,
                                               peaks=probe.maxima))
                    print(i, lanes, len(solved), PARENT in solved, round(elapsed,2), flush=True)
                    tmp = args.output.with_suffix(".partial")
                    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")
                    tmp.replace(args.output)
    finally:
        probe.stop.set()
        probe.thread.join()
    report.update(cpu_s=usage()-cpu, elapsed_s=time.perf_counter()-start, summary={})
    for lane in args.lanes:
        trials = [r for r in report["runs"] if r["lanes"] == lane and r["repeat"] >= 0]
        summary = {k:statistics.median(r[k] for r in trials) for k in ("through_fresh_s","through_reference_s","checked")}
        summary["search_s"] = statistics.median(r["metrics"]["search_s"] for r in trials)
        report["summary"][lane] = summary
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--repeats", type=int, choices=(1,2,3), default=3)
    parser.add_argument("--lanes", nargs="+", type=int, default=[1,4,8])
    args = parser.parse_args()
    if args.output.exists() or len(set(args.lanes)) != len(args.lanes):
        parser.error("Choose an unused output and distinct lane counts")
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp),args)
