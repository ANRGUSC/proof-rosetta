"""Measure JSON-line traffic on the 12-task crossover seed. No model requests."""
import json
from pathlib import Path
import subprocess
import tempfile

from run import Session, sweep, verify, BASE
from tasks import transfer


def replay(package):
    (package/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
    (package/"lakefile.toml").write_text('name = "Payloads"\n')
    subprocess.run(["lake","update"], cwd=package, check=True)
    tasks = transfer(4206987978)
    headers = [f"theorem {name} {binders} : {claim}" for name,binders,claim in tasks]
    session = Session(package, "Trial", timeout=300)
    def emit(arm, request, reply):
        print(json.dumps(dict(arm=arm, request=json.dumps(request,ensure_ascii=False), reply=json.dumps(reply))))
    try:
        proofs = []
        for header in headers:
            proof = None
            for tactic in BASE:
                request = dict(text=f"import Std\n{header} := by\n  {tactic}\n")
                result = session.check(**request)
                emit("sequential", request, result)
                if not any(d.get("severity") == 1 for d in result["diagnostics"]):
                    proof = [tactic]
                    break
            proofs.append(proof)
        reports = sweep(session, headers)
        emit("adaptive", dict(sweep=dict(headers=headers)), dict(draft=True,results=reports))
    finally:
        session.close()
    for scripts in [proofs, [r["proof"] for r in reports]]:
        verify(package, [dict(header=header, name=n, type=f"∀ {bs}, {p}", proof=script)
                         for (n,bs,p), header, script in zip(tasks, headers, scripts)])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        replay(Path(tmp))
