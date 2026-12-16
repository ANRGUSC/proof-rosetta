"""Generate a tiny synthetic atlas through both real audit gates. No provided proofs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-proof-atlas/scripts"))
from audit_lean import audit_batch
from auto_prove import plan, execute

STATEMENTS = {
    "Bound": "∀ n f : Nat, n = 3*f+1 → 2*f+1 ≤ n",
    "Overlap": "∀ n f : Nat, n = 3*f+1 → n+f < 2*(2*f+1)",
    "Parent": "Bound ∧ Overlap",
    "FalseClaim": "∀ b : Bool, b = true",
}
PAPER = {
    "Bound": "For natural n and f with n=3f+1, a quorum of size 2f+1 fits in n.",
    "Overlap": "For natural n and f with n=3f+1, twice the quorum size exceeds n+f.",
    "Parent": "Both the capacity and the strict quorum inequality hold.",
    "FalseClaim": "All Boolean values equal true.",
}


def trial(root, workers, batched=False, index=None):
    start = time.perf_counter()
    pkg = root/"lean"
    (pkg/"Statements").mkdir(parents=True)
    (pkg/"Proofs").mkdir()
    (pkg/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
    (pkg/"lakefile.toml").write_text('name = "Trial"\n[[lean_lib]]\nname = "Statements"\n'
                                    '[[lean_lib]]\nname = "Proofs"\n')
    (pkg/"Statements/Main.lean").write_text("import Std\n" + "".join(
        f"def {name} : Prop := {s}\n" for name, s in STATEMENTS.items()))
    (pkg/"Lock.lean").write_text("import Statements.Main\n")
    subprocess.run(["lake", "update"], cwd=pkg, check=True)
    paper = "".join(r"\begin{theorem}\label{" + name + "}" + text + "\\end{theorem}\n"
                    for name, text in PAPER.items())
    (root/"paper.tex").write_text(paper)
    (root/"reader.json").write_text(json.dumps(dict(dependencies=[
        dict(claim="Parent", prerequisite=k) for k in ("Overlap", "Bound")])))
    project = dict(tex=[dict(path="paper.tex", sha256=hashlib.sha256(paper.encode()).hexdigest())],
                   reader="reader.json", environments=["theorem"], work={})
    specs = [dict(contract="Lock.lean", expected=name, statement_only=True,
                  statements=["Statements"], target=["Statements.Main"]) for name in STATEMENTS]
    for name, receipt in zip(STATEMENTS, audit_batch(pkg, specs)):
        path = name+".json"
        (root/path).write_text(json.dumps(receipt))
        project["work"][name] = dict(status="drafted", statement_check=dict(
            audit=path, package="lean", expected=name))
    (root/"project.json").write_text(json.dumps(project))
    locked = time.perf_counter()
    tasks = plan(root)
    result = execute(tasks, workers=workers, quick=not batched, batched=batched, index=index,
                     readings={"Bound": "For every `n f : Nat`\nAssume `n = 3*f+1`\nShow `2*f+1 ≤ n`"})
    generated = time.perf_counter()
    print(json.dumps(result, ensure_ascii=False), file=sys.stderr, flush=True)
    if not result["results"]["FalseClaim"].get("negation"):
        raise ValueError("Failed to flag false claim")
    negative = "theorem rejectFalse : ¬ FalseClaim := by\n  " + "\n  ".join(
        result["results"]["FalseClaim"]["negation"]) + "\n"
    (pkg/"Proofs/Main.lean").write_text(result["assembly"] + negative)
    (pkg/"Contract.lean").write_text("import Proofs.Main\n")
    verify = [dict(contract="Contract.lean", expected=k, declaration=t["name"],
                   target=["Proofs.Main"], statements=["Statements"]) for k,t in tasks["tasks"].items()
              if k != "FalseClaim"]
    verify.append(dict(contract="Contract.lean", expected="FalseClaim", declaration="rejectFalse",
                       target=["Proofs.Main"], statements=["Statements"], refute=root/"FalseClaim.json"))
    proofs = audit_batch(pkg, verify)
    if proofs[-1].get("refutation") != result["locks"]["FalseClaim"]:
        raise ValueError("Negation was not checked against the original proposition")
    for item in proofs:
        if item["statement"]["sha256"] != result["locks"][item["expected"]] or item.get("assumes"):
            raise ValueError("Lost statement lock or introduced assumptions")
    stop = time.perf_counter()
    return dict(workers=workers, pool=result["pool"], batched=batched,
                index_sha256=hashlib.sha256(index.read_bytes()).hexdigest() if index else None,
                gate_s=locked-start, generation_and_check_s=generated-locked,
                audit_s=stop-generated, total_s=stop-start, assembly=result["assembly"],
                locks=result["locks"], verified={r["expected"]:r["axioms"] for r in proofs[:-1]},
                used_by_parent=proofs[2].get("used_local_theorems"),
                negation=negative, negation_axioms=proofs[-1]["axioms"],
                negation_lead=result["results"]["FalseClaim"]["negation"], llm_calls=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--batched", action="store_true")
    parser.add_argument("--index", type=Path)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    if args.index and not args.batched:
        parser.error("Use --batched with --index")
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(trial((args.root or Path(tmp)).resolve(), args.workers, args.batched, args.index), indent=2))
