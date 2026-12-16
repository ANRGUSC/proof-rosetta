"""Paired deterministic generation with a separate uninstrumented Lean process per arm."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-proof-atlas/scripts"))
from draft_lean import Session
from proof_search import search, sweep
from audit_lean import axiom_report
from tasks import cases

CLOCK = time.perf_counter
BASE = ["rfl", "assumption", "simp", "decide", "omega", "grind"]
ARMS = ["sequential", "batch", "portfolio", "unranked", "one_step", "sweep", "fixed_sweep", "adaptive_sweep"]


def verify(root, rows):
    program = "import Std\n"
    for row in rows:
        if not row["proof"]:
            continue
        body = "\n  ".join(row["proof"])
        program += f'{row["header"]} := by\n  {body}\n'
        program += f'example : {row["type"]} := {row["name"]}\n#print axioms {row["name"]}\n'
    run = subprocess.run(["lake", "env", "lean", "--stdin"], cwd=root, text=True,
                         input=program, capture_output=True, timeout=300)
    if run.returncode:
        raise RuntimeError(run.stdout + run.stderr)
    for row in rows:
        if row["proof"]:
            row["axioms"] = axiom_report(run.stdout, row["name"])
    return hashlib.sha256(program.encode()).hexdigest()


def usage():
    return [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]


def run_arm(root, tasks, arm):
    start = CLOCK()
    session = Session(root, "Trial", timeout=300)
    rows = []
    try:
        if arm == "sequential" or arm.endswith("sweep"):
            session.check("import Std\nexample : True := by trivial\n")
        else:
            search(session, "example : True", candidates=["trivial"])
        warm = CLOCK()
        if arm.endswith("sweep"):
            sent = session.sent_bytes
            reports = sweep(session, [f"theorem {name} {bs} : {c}" for name, bs, c in tasks],
                            ranked=arm != "fixed_sweep", enhanced=arm == "adaptive_sweep")
            per_task = (CLOCK() - warm)/len(tasks)
        for name, binders, claim in tasks:
            header = f"theorem {name} {binders} : {claim}"
            goal = ("∀ " + binders + ", " if binders else "") + claim
            begin = CLOCK()
            before = session.sent_bytes
            messages = 0
            if arm.endswith("sweep"):
                report = reports[len(rows)]
                proof, count = report["proof"], report["attempts"]
                messages = len(json.dumps(report, ensure_ascii=False).encode())
                before = session.sent_bytes if rows else sent
            elif arm == "sequential":
                proof = None
                for count, tactic in enumerate(BASE, 1):
                    report = session.check(f"import Std\n{header} := by\n  {tactic}\n")
                    messages += len(json.dumps(report, ensure_ascii=False).encode())
                    if not any(d.get("severity") == 1 for d in report["diagnostics"]):
                        proof = [tactic]
                        break
            else:
                report = search(session, header, candidates=BASE if arm == "batch" else None,
                                ranked=arm != "unranked", depth=1 if arm in ("batch", "one_step") else 2)
                proof, count = report["proof"], report["attempts"]
                messages = len(json.dumps(report, ensure_ascii=False).encode())
            rows.append(dict(name=name, header=header, type=goal, proof=proof, attempts=count,
                             sent_bytes=session.sent_bytes-before, reply_bytes=messages,
                             seconds=round(per_task if arm.endswith("sweep") else CLOCK()-begin, 6)))
            print(arm, name, proof, rows[-1]["seconds"], flush=True)
        finish = CLOCK()
    finally:
        session.close()
    check = CLOCK()
    artifact = verify(root, rows)
    end = CLOCK()
    resources = usage()
    return dict(arm=arm, rows=rows, sha256=artifact, verified=sum(bool(r["proof"]) for r in rows),
                setup_s=warm-start, search_s=finish-warm, check_s=end-check, end_to_end_s=end-start,
                median_s=statistics.median(r["seconds"] for r in rows),
                cpu_s=sum(r.ru_utime+r.ru_stime for r in resources),
                max_process_rss_kib=max(r.ru_maxrss for r in resources),
                proof_bytes=sum(len("\n  ".join(r["proof"] or []).encode()) for r in rows),
                reply_bytes=sum(r["reply_bytes"] for r in rows),
                llm_calls=0, input_tokens=0, output_tokens=0, model_cost_usd=0)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    p.add_argument("--seed", type=int)
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.child:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            version = subprocess.check_output(["lean", "--version"], text=True).strip()
            (root/"lean-toolchain").write_text("leanprover/lean4:v" + version.split()[2].strip(","))
            (root/"lakefile.toml").write_text('name = "trials"\n')
            subprocess.run(["lake", "update"], cwd=root, check=True)
            result = run_arm(root, cases(args.seed), args.arms[0])
            result.update(lean=version, python=platform.python_version(), seed=args.seed)
            with args.output.open("x", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
                f.write("\n")
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        for arm in args.arms:
            target = args.output / (arm + ".json")
            if target.exists():
                p.error(f"Refusing to replace {target}")
            subprocess.run([sys.executable, __file__, str(target), "--child", "--arms", arm,
                            *([] if args.seed is None else ["--seed", str(args.seed)])], check=True)
