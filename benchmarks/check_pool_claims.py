"""Validate recorded pooled assemblies on the trusted 29-goal development fixture."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from pool_claims import DEPS, PARENT, READINGS_LOCK, claims, digest, independent, readings


def check(paths):
    items = claims.cases()
    names = {name:f"result{i}" for i, (name,_,_) in enumerate(items)}
    source = "import Std\n" + "".join(
        f"def target{i} : Prop := ∀ {b}, {p}\n" for i,(_,b,p) in enumerate(items))
    refs = readings()
    reports = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
        (root/"lakefile.toml").write_text('name = "Replay"\n[[lean_lib]]\nname = "Targets"\n')
        (root/"Targets.lean").write_text(source)
        subprocess.run(["lake","build","Targets"], cwd=root, capture_output=True, check=True)
        for path in paths:
            report = json.loads(path.read_bytes())
            if (report["source"],report["inputs"],report["readings"]) != (digest(source),claims.LOCK,READINGS_LOCK):
                raise ValueError("Input locks changed")
            if not report["runs"] or {r["assembly"] for r in report["runs"]} != set(report["assemblies"]):
                raise ValueError("Missing run")
            for row in report["runs"]:
                solved = report["assemblies"][row["assembly"]]["solved"]
                if row["checked"] != len(solved) or row["parent"] != (PARENT in solved):
                    raise ValueError("Incorrect count")
            for key, item in report["assemblies"].items():
                program, solved = item["source"], item["solved"]
                if digest(program) != key or len(set(solved)) != len(solved):
                    raise ValueError("Damaged source or duplicate claim")
                closure = independent(root, program, [(names[k],refs[k]) for k in solved])
                if closure != item["axioms"]:
                    raise ValueError("Changed transitive axioms")
                # Inspect the elaborated proof term only after checking in a clean environment.
                if not set(DEPS+[PARENT]).issubset(solved):
                    raise ValueError("Missing dependency chain")
                expression = """import Lean.Elab.Command
""" + program + f"""
open Lean
run_meta do
  let some (.thmInfo info) := (← getEnv).find? `{names[PARENT]} | throwError "missing parent"
  for d in info.value.getUsedConstants do
    if d == `{names[DEPS[0]]} || d == `{names[DEPS[1]]} then logInfo ("DEP " ++ d.toString)
"""
                proc = subprocess.run(["lake","env","lean","--stdin"], input=expression, text=True,
                                      cwd=root, capture_output=True, check=True, timeout=300)
                deps = sorted(x[4:] for x in proc.stdout.splitlines() if x.startswith("DEP "))
                if deps != sorted(names[k] for k in DEPS):
                    raise ValueError("Incomplete proof-term dependency closure")
                reports[key] = dict(checked=len(closure), parent=PARENT, dependencies=DEPS)
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path)
    print(json.dumps(check(parser.parse_args().reports), indent=2))
