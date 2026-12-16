"""One statement audit and one joint proof audit around independently generated cells."""
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import digest, encode, jobs, read, stage, stage_generator, store
from worker import public_input, safe, statement_locks, usage


def generate(job):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        stage_generator(root, job["arm"])
        env = {k: os.environ[k] for k in ("PATH", "LANG", "ELAN_HOME", "LEAN_NUM_THREADS") if k in os.environ}
        env.update(HOME=tmp, MATHLIB_NO_CACHE_ON_UPDATE="1", GIT_ALLOW_PROTOCOL="file")
        start = time.perf_counter()
        proc = subprocess.run([sys.executable, "-I", "adapter.py"], cwd=root, env=env,
                              input=encode(public_input(job)), capture_output=True)
        elapsed = time.perf_counter()-start
        if proc.returncode:
            return dict(error=proc.stderr.decode(errors="replace")[-800:], generation_s=elapsed)
        response = json.loads(proc.stdout)
        rows = response["claims"]
        if rows.keys() - {c["id"] for c in job["case"]["claims"]}:
            raise ValueError("Unknown claim")
        return dict(proposals=rows, generation_s=elapsed, usage=usage(response))


def assemble(pkg, cells):
    from audit_lean import audit_batch

    modules, entries = [], []
    for i, cell in enumerate(cells):
        # Each module imports ONLY the shared statements. A result from one
        # paper, repetition or arm can never be imported into a different cell.
        ns = f"Cell{i}"
        source = f"import Statements.Main\nnamespace {ns}\n"
        present = False
        for name, row in cell["rows"].items():
            lines = row.get("proposal", {}).get("proof")
            if not (isinstance(lines, list) and 0 < len(lines) <= 1024 and all(map(safe, lines))):
                continue
            target = row["expected"]
            source += f"theorem trial_{name} : {target} := by\n  unfold {target}\n  "
            source += "\n  ".join(lines) + "\n"
            entries.append((ns, name, row))
            present = True
        if present:
            source += f"end {ns}\n"
            (pkg/f"Proofs/{ns}.lean").write_text(source)
            modules.append("Proofs."+ns)
            cell["assembly_sha256"] = digest(source.encode())
    if not entries:
        return
    (pkg/"Contract.lean").write_text("".join(f"import {mod}\n" for mod in modules))
    specs = [dict(contract="Contract.lean", target=modules, statements=["Statements"],
                  expected=row["expected"], declaration=f"{ns}.trial_{k}") for ns, k, row in entries]
    receipts = audit_batch(pkg, specs)
    if len(receipts) != len(entries):
        raise ValueError("Incomplete proof audit")
    for (ns, _, row), receipt in zip(entries, receipts):
        if (receipt["expected"] != row["expected"] or receipt["statement"]["sha256"] != row["lock"]
                or receipt.get("assumes") or receipt.get("axiom_ledger") or receipt.get("refutation")
                or any(not name.startswith(ns+".") for name in receipt["used_local_theorems"])):
            raise ValueError("Changed lock or inadmissible proof closure")
        row.update(ok=True, axioms=receipt["axioms"], used=receipt["used_local_theorems"],
                   proof_bytes=len("\n".join(row["proposal"]["proof"]).encode()))


def batch(locked, output):
    suite = locked["suite"]
    if not suite.get("shared_audit") or set(suite["tracks"]) != {"proof"}:
        raise ValueError("Expected a frozen proof-only batch")
    root = Path.cwd()
    stage(root/"verifier", suite["verifier"])
    sys.path.insert(0, str(root/"verifier"))
    pkg = root/"check"
    mapping, statements = {}, []
    for i, case in enumerate(suite["cases"]):
        for c in case["claims"]:
            name = f'p{i}_{c["id"]}'
            mapping[case["id"], c["id"]] = "spec_"+name
            statements.append(dict(id=name, reference=c["reference"]))
    start = time.perf_counter()
    locks = statement_locks(pkg, suite["pin"], statements)
    gate_s = time.perf_counter()-start
    cells = []
    for job in jobs(locked):
        key = digest(encode(job))
        checkpoint = output/(key+".draft.json")
        resumed = checkpoint.exists()
        if not resumed:
            store(checkpoint, dict(job=key, result=generate(job)))
        saved = read(checkpoint)
        if saved["job"] != key:
            raise ValueError("Bad generation checkpoint")
        result = saved["result"]
        candidates = result.pop("proposals", {})
        paper = job["case"]["id"]
        rows = {}
        for c in job["case"]["claims"]:
            k = c["id"]
            target = mapping[paper, k]
            rows[k] = dict(proposal=candidates.get(k, {}), expected=target, lock=locks[target], ok=False)
        cells.append(dict(paper=paper, arm=job["arm"]["id"], repeat=job["repeat"],
                          rows=rows, resumed=resumed, **result))
    verify = time.perf_counter()
    assemble(pkg, cells)
    check_s = time.perf_counter()-verify
    summary = {}
    for cell in cells:
        arm = summary.setdefault(cell["arm"], dict(verified=0, assigned=0, generation_s=0))
        arm["verified"] += sum(r["ok"] for r in cell["rows"].values())
        arm["assigned"] += len(cell["rows"])
        arm["generation_s"] += cell["generation_s"]
    resources = [resource.getrusage(w) for w in (resource.RUSAGE_CHILDREN, resource.RUSAGE_SELF)]
    return dict(gate_s=gate_s, verification_s=check_s, cells=cells, arms=summary,
                cpu_s=sum(r.ru_utime+r.ru_stime for r in resources),
                peak_process_rss_kib=max(r.ru_maxrss for r in resources))


if __name__ == "__main__":
    request = json.load(sys.stdin)
    print(json.dumps(batch(request["locked"], Path(request["output"])), allow_nan=False))
