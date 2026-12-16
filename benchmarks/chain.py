"""Generate a paper-derived parent by joining new prerequisite proofs in the same run."""
from pathlib import Path
import argparse
import hashlib
import json
import platform
import resource
import subprocess
import sys
import tempfile
import time

from claims import LOCK, cases
from claims.check import readings, READINGS_LOCK
from compare import ROOT, verify

sys.path.insert(0, str(ROOT/"build-proof-atlas"/"scripts"))
from draft_lean import Session
from proof_search import sweep

# Supplied DAG only. No supporting proof is available to search.
NAMES = ["tina_factor", "tina_product", "tina_monotone"]


def run(root):
    inputs = {n: f"theorem {n} {b} : {p}" for n,b,p in cases()}
    lean = subprocess.check_output(["lean", "--version"], text=True).strip()
    (root/"lean-toolchain").write_text("leanprover/lean4:v"+lean.split()[2].strip(","))
    (root/"lakefile.toml").write_text('name = "GeneratedChain"\n')
    subprocess.run(["lake", "update"], cwd=root, check=True)
    session = Session(root, "Trial", timeout=300)
    start = time.perf_counter()
    rows, context = [], ""
    try:
        session.check("import Std\nexample : True := by trivial\n")
        warm = time.perf_counter()
        for wave in (NAMES[:2], NAMES[2:]):
            prefix = "".join(f"have pr{i} := {r['decl']}; " for i,r in enumerate(rows))
            results = sweep(session, [inputs[n] for n in wave], context=context,
                            starts=[prefix]*len(wave))
            for n, result in zip(wave, results):
                if not result["proof"]:
                    raise RuntimeError(f"Unresolved {n}: {result}")
                rows.append(dict(decl=n, header=inputs[n], proof=result["proof"], verified=False,
                                 attempts=result["attempts"]))
                context += inputs[n]+" := by\n  "+"\n  ".join(result["proof"])+"\n"
        end = time.perf_counter()
    finally:
        session.close()
    expected = readings()
    for row in rows:
        row["type"] = expected[row["decl"]]
    hashes = verify(root, rows)
    if not all(r["verified"] for r in rows):
        raise ValueError(rows)
    through_check = time.perf_counter()
    # Independent readout. Recheck generated code, inspect kernel expressions, do not
    # import this metaprogram into either drafts or the uninstrumented type check.
    inspect = """import Lean.Elab.Command
import Std
""" + context + """
open Lean
run_meta do
  let some (.thmInfo info) := (← getEnv).find? `tina_monotone | throwError "missing parent"
  for d in info.value.getUsedConstants do
    if d == `tina_factor || d == `tina_product then logInfo ("DEP " ++ d.toString)
"""
    proc = subprocess.run(["lake","env","lean","--stdin"], input=inspect, text=True, cwd=root,
                          capture_output=True, timeout=300)
    deps = sorted(s[4:] for s in proc.stdout.splitlines() if s.startswith("DEP "))
    if proc.returncode or deps != NAMES[:2]:
        raise ValueError(proc.stdout + proc.stderr)
    finish = time.perf_counter()
    usage = [resource.getrusage(k) for k in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return dict(claims_lock=LOCK, readings_lock=READINGS_LOCK, lean=lean, python=platform.python_version(),
                generator=hashlib.sha256((ROOT/"build-proof-atlas/scripts/proof_search.py").read_bytes()).hexdigest(),
                rows=rows, verified=3, assembly_hashes=hashes, parent_dependencies=deps,
                setup_s=warm-start, search_s=end-warm, through_fresh_check_s=through_check-start,
                through_dependency_check_s=finish-start, wire_sent_bytes=session.sent_bytes,
                cpu_s=sum(r.ru_utime+r.ru_stime for r in usage),
                max_process_rss_kib=max(r.ru_maxrss for r in usage), llm_calls=0, interventions=0,
                input_tokens=0, output_tokens=0, model_cost_usd=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = run(Path(tmp))
    with args.output.open("x") as out:
        print(json.dumps(result,ensure_ascii=False,indent=2), file=out)
    print(result["parent_dependencies"], result["through_dependency_check_s"])
