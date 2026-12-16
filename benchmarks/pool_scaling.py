"""Crossover on new generations of a frozen development DAG. See references/pool.md."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from tasks import cases, transfer

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "cb65bc73406d912baced0e2b7a6737fe84a9679c"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def workload(package, blocks):
    # Case statements only. No source proofs, solved database or learning history.
    leaves = cases()[:8] + [(f"{k}_{i}", b, t) for i in range(blocks)
                            for k,b,t in transfer(4275303763+i)]
    # Quantified hypotheses in a Prop definition do not appear in the body.
    # Prefix their binder names rather than suppressing the Lean linter.
    rows = []
    for k,bs,claim in leaves:
        bs = re.sub(r"\((h[n'u]?|k(?= : y ≤)) :", r"(_\1 :", bs)
        rows.append((k, ("∀ " + bs + ", " if bs else "") + claim, []))
    rows += [("paperPair", "markov_shift ∧ tina_time", ["markov_shift","tina_time"]),
             ("engPair", "replicas_0 ∧ delivery_0", ["replicas_0","delivery_0"]),
             ("parent", "paperPair ∧ engPair", ["paperPair","engPair"])]
    source = "import Std\n" + "".join(f"def {k} : Prop := {t}\n" for k,t,_ in rows)
    tasks = {k: dict(expected=k, hint=t, module="Targets", deps=deps, name="proof_"+k,
                     package=str(package), lock=digest(source+"\n"+k), path=3 if not deps else 1)
             for k,t,deps in rows}
    waves = [[k for k,_,_ in leaves], ["paperPair","engPair"], ["parent"]]
    return dict(tasks=tasks, waves=waves), source


class Probe:
    """Sample aggregate physical footprints of this process tree, including fresh Lean."""
    def __init__(self):
        self.stop, self.thread = threading.Event(), threading.Thread(target=self.run)
        self.maxima = {}
        self.ticks = os.sysconf("SC_CLK_TCK")
        self.phase = "search"
        self.running = {}

    def sample(self):
        tree = {os.getpid()}
        nodes = {}
        for path in Path("/proc").glob("[0-9]*/stat"):
            try:
                stat = path.read_text().rpartition(") ")[2].split()
                nodes[int(path.parent.name)] = (int(stat[1]), stat)
            except (OSError, ValueError, IndexError):
                pass
        while True:
            old = len(tree)
            tree.update(pid for pid, (parent, _) in nodes.items() if parent in tree)
            if old == len(tree):
                break
        totals = dict(rss_kib=0, pss_kib=0, processes=len(tree))
        for pid in tree:
            try:
                s = nodes[pid][1]
                v = {"cpu_s":(int(s[11])+int(s[12]))/self.ticks,
                     "major_faults":int(s[9]), "minor_faults":int(s[7])}
                for line in Path(f"/proc/{pid}/io").read_text().splitlines():
                    k, n = line.split(": ")
                    if k in ("read_bytes","syscr","syscw"):
                        v[k] = int(n)
                self.running[pid] = v
                for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
                    if line.startswith(("Rss:", "Pss:")):
                        totals[line[:3].lower()+"_kib"] += int(line.split()[1])
            except (KeyError, ValueError, OSError):
                pass
        stat = self.maxima.setdefault(self.phase, {"samples":0})
        for k,n in totals.items():
            stat[k] = max(n, stat.get(k, 0))
        stat["samples"] += 1

    def run(self):
        while not self.stop.wait(.075):
            self.sample()

    def counts(self):
        return {k:sum(row.get(k,0) for row in list(self.running.values()))
                for k in ("cpu_s","major_faults","minor_faults","read_bytes","syscr","syscw")}


def usage():
    rows = [resource.getrusage(s) for s in (resource.RUSAGE_CHILDREN, resource.RUSAGE_SELF)]
    return sum(r.ru_utime+r.ru_stime for r in rows)


def child(args):
    sys.path.insert(0, str(args.scripts))
    import auto_prove as ap
    backend, workers = args.arm.split(":")
    legacy = backend == "baseline"
    plan, source = workload(args.package, args.blocks)
    if (args.package/"Targets.lean").read_text() != source:
        raise RuntimeError("Statement drift")
    pool = nullcontext() if legacy else ap.DraftPool()
    probe = Probe()
    real_check = ap.independent
    def fresh(*a, **kw):
        probe.phase = "independent"
        t = time.perf_counter()
        result = real_check(*a, **kw)
        fresh.elapsed = time.perf_counter()-t
        return result
    ap.independent = fresh
    probe.thread.start()
    runs = []
    cpu = usage()
    start = time.perf_counter()
    try:
        with pool as warm:
            for _ in range(args.repeats):
                probe.phase, probe.maxima = "search", {}
                probe.sample()
                prev = probe.counts()
                t = time.perf_counter()
                kwargs = {} if legacy else dict(pool=warm, backend=backend)
                out = ap.execute(plan, workers=int(workers), quick=True, **kwargs)
                elapsed = time.perf_counter()-t
                probe.sample()
                metrics = out.get("pool", dict(workers=int(workers), search_s=elapsed-fresh.elapsed,
                                                independent_s=fresh.elapsed))
                if "proof_parent" not in out["axioms"]:
                    raise RuntimeError(str(out["results"])[:4000])
                proofs = {k: v["proof"] for k,v in out["results"].items() if v["proof"]}
                if len(proofs) != len(out["axioms"]):
                    raise RuntimeError("Missing independent audit")
                runs.append(dict(elapsed_s=elapsed, solved=len(proofs), metrics=metrics,
                                 sampled={k:v-prev[k] for k,v in probe.counts().items()},
                                 peaks=probe.maxima, proof_sha256=digest(json.dumps(proofs, sort_keys=True)),
                                 proof_bytes=sum(len("\n".join(p).encode()) for p in proofs.values())))
                print(args.arm, runs[-1]["solved"], elapsed, flush=True, file=sys.stderr)
    finally:
        probe.stop.set()
        probe.thread.join()
    total = time.perf_counter()-start
    cpu = usage()-cpu
    print(json.dumps(dict(arm=args.arm, workers=int(workers), cpu_s=cpu, elapsed_s=total,
                          mean_cores=cpu/total, runs=runs, last_assembly=out["assembly"],
                          last_axioms=out["axioms"])))


def freeze(scripts, revision):
    if revision:
        scripts.mkdir()
        rev = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options", revision+"^{commit}"],
                                      cwd=ROOT, text=True).strip()
        archive = subprocess.check_output(["git","archive", rev+":build-proof-atlas/scripts"], cwd=ROOT)
        subprocess.run(["tar","-xf","-","-C",str(scripts)], input=archive, check=True)
        return rev
    shutil.copytree(ROOT/"build-proof-atlas/scripts", scripts, ignore=shutil.ignore_patterns("__pycache__"))
    return "workspace"


def main(args):
    if args.output.exists() and not args.resume:
        raise FileExistsError(args.output)
    version = subprocess.check_output(["lean","--version"], text=True).strip()
    with tempfile.TemporaryDirectory() as d:
        pkg = Path(d)
        pin = "leanprover/lean4:v" + version.split()[2].strip(",")
        plan, source = workload(pkg, args.blocks)
        (pkg/"lean-toolchain").write_text(pin)
        (pkg/"lakefile.toml").write_text('name = "Scale"\n[[lean_lib]]\nname = "Targets"\n')
        (pkg/"Targets.lean").write_text(source)
        subprocess.run(["lake","build","Targets"], check=True, cwd=pkg)
        current = pkg/".revision"
        rev = freeze(current, args.revision)
        output = dict(lean=version, python=platform.python_version(), baseline=BASELINE, blocks=args.blocks,
                      lean_num_threads=os.getenv("LEAN_NUM_THREADS"),
                      lean_import_workers=os.getenv("LEAN_IMPORT_WORKERS"),
                      files={k:digest((current/k).read_text()) for k in
                             ("pool.py","Pool.lean","auto_prove.py","draft_lean.py","proof_search.py","Portfolio.lean")},
                      tasks=len(plan["tasks"]), statement_sha256=digest(source), llm_calls=0,
                      input_tokens=0, output_tokens=0, model_cost_usd=0, arms=[])
        if args.resume:
            prior = json.loads(args.output.read_text())
            if any(output[k] != prior[k] for k in output if k != "arms"):
                raise ValueError("Changed benchmark manifest")
            if any(len(arm["runs"]) != args.repeats for arm in prior["arms"]):
                raise ValueError("Changed repetition count")
            output["arms"] = prior["arms"]
        output["revision"] = rev
        for arm in args.arms:
            if any(a["arm"] == arm for a in output["arms"]):
                continue
            scripts = current
            if arm.startswith("baseline:"):
                scripts = pkg/".baseline"
                if not scripts.exists():
                    freeze(scripts, BASELINE)
            result = subprocess.check_output(
                [sys.executable, str(Path(__file__).resolve()), str(args.output), "--arm", arm, "--scripts",
                 str(scripts), "--package", str(pkg), "--blocks", str(args.blocks), "--repeats", str(args.repeats)],
                text=True, timeout=600)
            output["arms"].append(json.loads(result))
            digests = {r["proof_sha256"] for a in output["arms"] for r in a["runs"]}
            output["identical_scripts"] = len(digests) == 1
            tmp = args.output.with_suffix(".tmp")
            tmp.write_text(json.dumps(output, indent=2, ensure_ascii=False)+"\n")
            tmp.replace(args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--arms", nargs="+", default=["baseline:1", "shared:4", "shared:1", "shared:8", "shared:2"])
    parser.add_argument("--blocks", type=int, default=1, choices=range(1,11))
    parser.add_argument("--repeats", type=int, default=3, choices=range(1,11))
    parser.add_argument("--revision", help="Freeze scripts from this trusted revision instead of the workspace")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--arm")
    parser.add_argument("--scripts", type=Path)
    parser.add_argument("--package", type=Path)
    args = parser.parse_args()
    child(args) if args.arm else main(args)
