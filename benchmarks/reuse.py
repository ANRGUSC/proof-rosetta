"""Non-blind ablations of history and retrieval with a full local declaration index."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-proof-atlas/scripts"))
from auto_prove import independent
from draft_lean import Session
from premises import Index
from proof_search import History, search


def run(package, db):
    (package/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
    (package/"lakefile.toml").write_text('name = "Reuse"\n')
    subprocess.run(["lake","update"], cwd=package, check=True)
    session = Session(package, "Trial", timeout=300)
    try:
        search(session, "example : True", candidates=["trivial"])
        rows = []
        history = History(package/"history.db")
        for name, goal, ty, kwargs in [
            ("cold", "(m n : Nat) (h : m < n) : m+1 ≤ n", "∀ m n : Nat, m < n → m+1 ≤ n",
             dict(history=history, candidates=["rfl","assumption","omega"])),
            ("learned", "(a b : Nat) (h : a < b) : a+1 ≤ b", "∀ a b : Nat, a < b → a+1 ≤ b",
             dict(history=history, candidates=["rfl","assumption","omega"])),
            ("noIndex", "(x : Int) : 0 ≤ x^2", "∀ x : Int, 0 ≤ x^2", {}),
            ("withIndex", "(x : Int) : 0 ≤ x^2", "∀ x : Int, 0 ≤ x^2", dict(index=db)),
        ]:
            header = f"theorem {name} {goal}"
            report = search(session, header, depth=1, **kwargs)
            rows.append(dict(name=name, header=header, type=ty, proof=report["proof"],
                             attempts=report["attempts"], elapsed_ms=report["elapsed_ms"]))
    finally:
        session.close()
    source = "import Std\n"
    declarations = []
    for r in rows:
        if r["proof"]:
            source += r["header"] + " := by\n  " + "\n  ".join(r["proof"])+"\n"
            declarations.append((r["name"],r["type"]))
    return dict(rows=rows, axioms=independent(package,source,declarations))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("index", type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(run(Path(tmp),Index(args.index)), indent=2))
