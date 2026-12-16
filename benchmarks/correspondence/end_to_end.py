"""Real Gate 1, separated provable mutant, dependent relock, draft search and final audit."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"build-proof-atlas/scripts"))
import atlas
import audit_lean
from auto_prove import plan, execute, recover_controlled
from correspondence import project, workflow


def trial(root):
    start = time.monotonic()
    pkg = root/"lean"
    for folder in ("Statements", "Proofs"):
        (pkg/folder).mkdir(parents=True)
    (pkg/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
    (pkg/"lakefile.toml").write_text('name = "Test"\n[[lean_lib]]\nname = "Statements"\n'
                                    '[[lean_lib]]\nname = "Proofs"\n')
    subprocess.run(["lake", "update"], cwd=pkg, check=True, stdout=sys.stderr)
    tex = r"""\begin{theorem}\label{base}For every natural number n.
Assume (n is less than 4).
Then (n is at most 4).\end{theorem}
\begin{theorem}\label{child}$\forall n \in \mathbb{N}, n < 4 \implies n \le 5$.\end{theorem}
"""
    (root/"paper.tex").write_text(tex)
    (root/"reader.json").write_text(json.dumps(dict(dependencies=[dict(claim="child", prerequisite="base")])))
    p = dict(tex=[dict(path="paper.tex", sha256=hashlib.sha256(tex.encode()).hexdigest())],
             reader="reader.json", environments=["theorem"], work={})
    (root/"project.json").write_text(json.dumps(p))
    original = "∀ n : Nat, n < 3 → n ≤ 4"
    (pkg/"Statements/Base.lean").write_text("import Std\ndef Base : Prop := "+original+"\n")
    (pkg/"Lock.lean").write_text("import Statements.Base\n")
    receipt, = audit_lean.audit_batch(pkg, [dict(contract="Lock.lean", expected="Base",
        statement_only=True, statements=["Statements"], target=["Statements.Base"])])
    p["work"]["base"] = dict(status="drafted", statement_check=project.store_lock(root, receipt, "lean"))
    (root/"project.json").write_text(json.dumps(p))
    assert project.install(root, "lean", ["child"]) == ["child"]
    before = plan(root)
    assert not before["tasks"] and set(before["blocked"]) == {"base","child"}
    tasks, repairs = recover_controlled(root, [], before)
    assert len(repairs) == 1 and "rechecked" in repairs[0], repairs
    stale = repairs[0]["rechecked"]
    assert stale == ["base", "child"]
    assert tasks["waves"] == [["base"], ["child"]], tasks
    drafts = execute(tasks, quick=True)
    assert all(drafts["results"][k].get("proof") for k in stale), drafts["results"]
    (pkg/"Proofs/Final.lean").write_text(drafts["assembly"])
    (pkg/"Final.lean").write_text("import Proofs.Final\n")
    specs = [dict(contract="Final.lean", expected=t["expected"], declaration=t["name"],
                  target=["Proofs.Final"], statements=["Statements"]) for t in tasks["tasks"].values()]
    final = audit_lean.audit_batch(pkg, specs)
    p = json.loads((root/"project.json").read_bytes())
    for cid, r in zip(stale, final):
        assert r["statement"]["sha256"] == drafts["locks"][cid]
        path = cid+".json"
        (root/path).write_text(json.dumps(r))
        p["work"][cid].update(status="closed", closure=dict(package="lean", expected=r["expected"],
            audit=path, declaration=r["declaration"]), checked_inputs={"lean/"+k:v for k,v in r["checked_inputs"].items()})
    (root/"project.json").write_text(json.dumps(p))
    last = workflow.audit_project(root, check=True, save=True, phase="after final proof")
    assert all(r["status"] == "aligned" for r in last.values())
    separation = workflow.histories(root,"base")[0]
    assert separation["status"] == "separated" and separation["binding"]["statement"] != drafts["locks"]["base"]
    display = workflow.audit_project(root)
    assert display["base"].get("text_witness") == "exact", display["base"].keys()
    assert display["child"].get("text_witness") == "canonical"
    assert all(display[k]["controlled_match"] for k in stale)
    return dict(original=original, blocked=before["blocked"], assignment=separation["counterexamples"],
                rechecked=stale, assembly=drafts["assembly"], locks=drafts["locks"],
                proof_axioms={r["expected"]:r["axioms"] for r in final},
                final={cid:dict(status=r["status"], text=r["text_witness"], certificate=r["kernel"]["sha256"]) for cid,r in last.items()},
                seconds=time.monotonic()-start, llm_calls=0)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(trial(Path(folder)), indent=2, ensure_ascii=False))
