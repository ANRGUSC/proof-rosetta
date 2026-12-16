"""Repeated within-session crossover. Each verification launches fresh Lean."""
import argparse
import json
from pathlib import Path
import platform
import resource
import secrets
import statistics
import subprocess
import tempfile
import time

from run import BASE, Session, sweep, verify
from tasks import transfer


def one(session, tasks, arm):
    headers = [f"theorem {n} {bs} : {p}" for n,bs,p in tasks]
    start = time.perf_counter()
    sent, responses, rows, reports = session.sent_bytes, 0, [], []
    if arm == "sequential":
        for header in headers:
            proof = None
            for i, tactic in enumerate(BASE):
                res = session.check(f"import Std\n{header} := by\n  {tactic}\n")
                responses += len(json.dumps(res, ensure_ascii=False).encode())
                if not any(d.get("severity") == 1 for d in res["diagnostics"]):
                    proof = [tactic]
                    break
            reports.append(dict(proof=proof, attempts=i+1))
    else:
        reports = sweep(session, headers, enhanced=arm=="adaptive")
        responses = len(json.dumps(reports, ensure_ascii=False).encode())
    elapsed = time.perf_counter()-start
    for (name, bs, claim), header, report in zip(tasks, headers, reports):
        ty = ("∀ " + bs + ", " if bs else "") + claim
        rows.append(dict(name=name, header=header, type=ty, proof=report["proof"], attempts=report["attempts"]))
    return dict(arm=arm, verified=sum(bool(r["proof"]) for r in rows), rows=rows,
                proof_bytes=sum(len("\n  ".join(r["proof"] or []).encode()) for r in rows),
                search_s=elapsed, reply_bytes=responses, sent_bytes=session.sent_bytes-sent)


def run(root, seed, blocks=1):
    version = subprocess.check_output(["lean","--version"], text=True).strip()
    (root/"lean-toolchain").write_text("leanprover/lean4:v" + version.split()[2].strip(","))
    (root/"lakefile.toml").write_text('name = "Crossover"\n')
    subprocess.run(["lake","update"], cwd=root, check=True)
    tasks = transfer(seed)
    if blocks > 1:
        tasks = [(f"{name}_{i}", binders, claim) for i in range(blocks)
                 for name, binders, claim in transfer(seed+i)]
    session = Session(root, "Trial", timeout=300)
    arms = ["sequential", "basic", "adaptive"]
    results = []
    try:
        start = time.perf_counter()
        session.check("import Std\nexample : True := by trivial\n")
        setup = time.perf_counter()-start
        # Latin square. Flush the previous document between arms and do not reuse results.
        for i in range(3):
            for arm in arms[i:]+arms[:i]:
                session.check(f"import Std\n-- reset {len(results)}\n")
                result = one(session, tasks, arm)
                print(arm, result["verified"], result["search_s"], flush=True)
                results.append(result)
    finally:
        session.close()
    for result in results:
        start = time.perf_counter()
        result["sha256"] = verify(root, result["rows"])
        result["verify_s"] = time.perf_counter()-start
        result["warm_total_s"] = result["search_s"]+result["verify_s"]
    summary = {}
    for arm in arms:
        group = [r for r in results if r["arm"] == arm]
        if len({r["sha256"] for r in group}) != 1:
            raise RuntimeError("Proof script varied across repetitions")
        summary[arm] = {k: statistics.median(r[k] for r in group) for k in
                        ("search_s","verify_s","warm_total_s","reply_bytes","sent_bytes","verified","proof_bytes")}
    usage = [resource.getrusage(which) for which in (resource.RUSAGE_CHILDREN, resource.RUSAGE_SELF)]
    return dict(seed=seed, blocks=blocks, lean=version, python=platform.python_version(), shared_setup_s=setup,
                summary=summary, cpu_s=sum(r.ru_utime+r.ru_stime for r in usage),
                max_process_rss_kib=max(r.ru_maxrss for r in usage), llm_calls=0,
                input_tokens=0, output_tokens=0, model_cost_usd=0, results=results)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--seed", type=int, default=secrets.randbits(32))
    p.add_argument("--blocks", type=int, choices=range(1, 11), default=1)
    args = p.parse_args()
    print("Seed", args.seed, flush=True)
    if args.output.exists():
        p.error("Choose a fresh output path")
    with tempfile.TemporaryDirectory() as tmp:
        report = run(Path(tmp), args.seed, args.blocks)
        with args.output.open("x") as file:
            print(json.dumps(report, ensure_ascii=False, indent=2), file=file)
        print(report["summary"])
