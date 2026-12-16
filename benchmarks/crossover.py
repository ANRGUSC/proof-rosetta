"""Within-server ablations of the development sweep. Fresh verification for every arm."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter as now

from compare import ROOT, VERSIONS, digest, setup, verify, generate
import claims
from claims.check import readings, READINGS_LOCK

sys.path.insert(0, str(ROOT/"build-proof-atlas"/"scripts"))
import proof_search
from draft_lean import Session


def snapshot(tmp):
    setup(tmp, "adaptive")
    spec = importlib.util.spec_from_file_location("original", tmp/"old/proof_search.py")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    sys.path.pop(0)
    return old


def compact(record):
    """Store repeat-identical proposal rows once, preserving every timing and check."""
    if "proposals" in record:
        return record
    proposals = record["proposals"] = {}
    for item in record["trials"]:
        rows = item.pop("rows")
        key = digest(json.dumps(rows, sort_keys=True).encode())
        proposals.setdefault(key, rows)
        item["proposals_sha256"] = key
    return record


def run(tmp, repeats, arms, output, index):
    old = snapshot(tmp)
    version = subprocess.check_output(["lean", "--version"], text=True).strip()
    package = tmp/"Trial"
    package.mkdir()
    (package/"lean-toolchain").write_text("leanprover/lean4:v"+version.split()[2].strip(","))
    (package/"lakefile.toml").write_text('name = "Trial"\n')
    subprocess.run(["lake", "update"], cwd=package, check=True)
    tasks = claims.cases()
    headers = [f"theorem prTrial{i} {b} : {p}" for i, (_, b, p) in enumerate(tasks)]
    session = Session(package, "Trial", timeout=300)
    results = []
    start = now()
    try:
        session.check("import Std\nexample : True := by trivial\n")
        cold = now()-start
        for i in range(repeats):
            order = arms[i%len(arms):]+arms[:i%len(arms)]
            for arm in order:
                session.check("import Std\n-- new draft "+str(len(results))+"\n")
                t = now()
                if arm == "baseline":
                    rows = old.sweep(session, headers)
                elif arm in ("batched", "batched-semantic"):
                    rows = generate(arm, session, headers, index if arm=="batched-semantic" else None)
                elif arm == "revised":
                    rows = proof_search.sweep(session, headers)
                else:
                    rows = proof_search.sweep(session, headers, heartbeats=int(arm))
                elapsed = now()-t
                proposals = [dict(id=name, decl=f"prTrial{j}", header=headers[j],
                                  proof=r["proof"], verified=False, attempts=r["attempts"])
                             for j, ((name, _, _), r) in enumerate(zip(tasks, rows))]
                print(i, arm, "search_s", elapsed, "drafts", sum(bool(r["proof"]) for r in rows), flush=True)
                results.append(dict(repeat=i, arm=arm, search_s=elapsed, rows=proposals))
    finally:
        session.close()
    expected = readings()
    for trial in results:
        for row in trial["rows"]:
            row["type"] = expected[row["id"]]
        t = now()
        trial["assemblies"] = verify(package, [r for r in trial["rows"] if r["proof"]])
        trial["check_s"] = now()-t
        trial["warm_s"] = trial["search_s"]+trial["check_s"]
        trial["verified"] = sum(r["verified"] for r in trial["rows"])
        trial["solved"] = [r["id"] for r in trial["rows"] if r["verified"]]
        trial["script_bytes"] = sum(len("\n  ".join(r["proof"]).encode()) for r in trial["rows"] if r["verified"])
        print(trial["arm"], trial["verified"], "checked", trial["check_s"], flush=True)
    summary = {}
    for arm in arms:
        runs = [r for r in results if r["arm"]==arm]
        summary[arm] = {key: statistics.median(r[key] for r in runs)
                        for key in ("search_s", "check_s", "warm_s", "verified", "script_bytes")}
        summary[arm]["stable"] = all(r["assemblies"] == runs[0]["assemblies"] for r in runs)
    print(summary)
    usage = [resource.getrusage(k) for k in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN)]
    record = dict(inputs=claims.LOCK, readings=READINGS_LOCK, baseline=VERSIONS["adaptive"],
                  treatment=digest(Path(proof_search.__file__).read_bytes()), lean=version,
                  python=platform.python_version(), lean_threads=os.getenv("LEAN_NUM_THREADS"),
                  shared_setup_s=cold, summary=summary, cpu_s=sum(r.ru_utime+r.ru_stime for r in usage),
                  max_process_rss_kib=max(r.ru_maxrss for r in usage), trials=results,
                  llm_calls=0, input_tokens=0, output_tokens=0, model_cost_usd=0, interventions=0)
    if index:
        record["index_sha256"] = digest(index.read_bytes())
    compact(record)
    with output.open("x") as f:
        print(json.dumps(record, ensure_ascii=False, indent=2), file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--index", type=Path)
    p.add_argument("--arms",nargs="+",default=["baseline","revised","10000"])
    args = p.parse_args()
    if args.output.exists() or args.repeats < 1 or len(set(args.arms)) != len(args.arms):
        p.error("Choose a fresh output, positive repeats and distinct arms")
    if ("batched-semantic" in args.arms) != bool(args.index):
        p.error("Use --index only with batched-semantic")
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp), args.repeats, args.arms, args.output, args.index)
