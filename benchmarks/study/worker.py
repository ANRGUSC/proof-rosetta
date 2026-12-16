"""A fresh supervisor per paper, repetition, track and arm. Linux resource accounting."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
import time

CLOCK = time.perf_counter
FORBIDDEN = re.compile(
    r"[\r\n#]|--|/-|\b(?:sorry|sorryAx|admit|axiom|native_decide|unsafe|run_tac|elab|"
    r"macro|run_cmd|import|namespace|theorem|lemma|instance|opaque|def|set_option|"
    r"initialize|syntax|notation|infix|attribute|partial|extern|implemented_by)\b")
USAGE = ("llm_calls", "input_tokens", "output_tokens", "model_cost_usd", "human_interventions")


def public_input(job):
    track = job["track"]
    tasks = []
    for c in job["case"]["claims"]:
        task = dict(id=c["id"], deps=c.get("deps", []))
        if track == "proof":
            task["statement"] = c["reference"]
        else:
            task["manuscript"] = c["manuscript"]
            if track == "correspondence":
                task["candidate"] = c["candidate"]
        tasks.append(task)
    return dict(track=track, claims=tasks, seed=job["seed"], pin=job["pin"],
                mode=job["arm"]["mode"])


def usage(response):
    out = response.get("usage", {})
    for key in USAGE:
        value = out.get(key)
        types = (float, int) if key == "model_cost_usd" else (int,)
        if type(value) not in types or not math.isfinite(value) or value < 0:
            raise ValueError(f"Missing or invalid {key}")
    if not out["llm_calls"] and any(out[k] for k in USAGE[1:4]):
        raise ValueError("Tokens/fees without a model interaction")
    if out["llm_calls"] and not all(out.get(k) for k in ("model", "pricing_date", "ledger_sha256")):
        raise ValueError("Missing model, price date or ledger digest")
    return out


def safe(value):
    return isinstance(value, str) and 0 < len(value) <= 16384 and bool(value.strip()) and not FORBIDDEN.search(value)


def defeq(candidate, reference):
    if not safe(candidate):
        return False
    cmd = f"import Std\ntheorem matchCheck : ({reference} : Prop) = ({candidate}) := by rfl\n"
    cmd += "#print axioms matchCheck\n"
    proc = subprocess.run(["lean", "--stdin"], input=cmd, text=True, capture_output=True)
    if proc.returncode or "warning:" in proc.stdout + proc.stderr:
        return False
    from audit_lean import axiom_report
    axiom_report(proc.stdout, "matchCheck")
    return True


def statement_locks(pkg, pin, claims):
    from audit_lean import audit_batch
    (pkg/"Statements").mkdir(parents=True)
    (pkg/"Proofs").mkdir()
    (pkg/"lean-toolchain").write_text(pin)
    (pkg/"lakefile.toml").write_text('name = "Checks"\n[[lean_lib]]\nname = "Statements"\n'
                                    '[[lean_lib]]\nname = "Proofs"\n')
    source = "import Std\n" + "".join(
        f'def spec_{c["id"]} : Prop := {c["reference"]}\n' for c in claims)
    (pkg/"Statements/Main.lean").write_text(source)
    (pkg/"Lock.lean").write_text("import Statements.Main\n")
    subprocess.run(["lake", "update"], cwd=pkg, stdout=sys.stderr, check=True)
    specs = [dict(contract="Lock.lean", expected="spec_"+c["id"], statement_only=True,
                  statements=["Statements"], target=["Statements.Main"]) for c in claims]
    receipts = audit_batch(pkg, specs)
    locks = {r["expected"]: r["statement"]["sha256"] for r in receipts}
    if set(locks) != {s["expected"] for s in specs}:
        raise ValueError("Incomplete statement audit")
    return locks


def audit_proofs(pkg, rows, locks):
    """Batch if possible. Isolate a broken proposal without losing unrelated successes."""
    from audit_lean import audit_batch
    selected = [k for k, row in rows.items() if row.get("eligible")]
    if not selected:
        return
    (pkg/"Contract.lean").write_text("import Proofs.Main\n")

    def check(keys):
        if not keys:
            return
        source = "import Statements.Main\n" + "".join(
            f"theorem trial_{k} : spec_{k} := by\n  unfold spec_{k}\n  " +
            "\n  ".join(rows[k]["proposal"]["proof"]) + "\n" for k in keys)
        (pkg/"Proofs/Main.lean").write_text(source)
        specs = [dict(contract="Contract.lean", expected="spec_"+k, declaration="trial_"+k,
                      statements=["Statements"], target=["Proofs.Main"]) for k in keys]
        receipts = audit_batch(pkg, specs)
        if len(receipts) != len(keys):
            raise ValueError("Incomplete proof audit")
        for k, r in zip(keys, receipts):
            if (r["expected"] != "spec_"+k or r["statement"]["sha256"] != locks["spec_"+k]
                    or r.get("assumes") or r.get("axiom_ledger") or r.get("refutation")):
                raise ValueError("Conditional, refuted, or stale proof")
        for k, r in zip(keys, receipts):
            rows[k].update(ok=True, axioms=r["axioms"], used=r["used_local_theorems"],
                           assembly_sha256=hashlib.sha256(source.encode()).hexdigest(),
                           proof_bytes=len("\n".join(rows[k]["proposal"]["proof"]).encode()))
    try:
        check(selected)
    except (RuntimeError, ValueError) as batch_error:
        if len(selected) == 1:
            rows[selected[0]]["rejected"] = str(batch_error)[:500]
            return
        accepted = []
        for k in selected:
            try:
                check(accepted + [k])
            except (RuntimeError, ValueError) as error:
                rows[k]["rejected"] = str(error)[:500]
            else:
                accepted.append(k)


def supervise(job, gen, pkg):
    started = CLOCK()
    track = job["track"]
    claims = job["case"]["claims"]
    proofs = track in ("proof", "paper")
    locks = statement_locks(pkg, job["pin"], claims) if proofs else {}
    gen_start = CLOCK()
    env = {k: os.environ[k] for k in ("PATH", "LANG", "ELAN_HOME", "LEAN_NUM_THREADS") if k in os.environ}
    env.update(HOME=str(gen), PYTHONNOUSERSITE="1", MATHLIB_NO_CACHE_ON_UPDATE="1", GIT_ALLOW_PROTOCOL="file")
    proc = subprocess.run([sys.executable, "-I", "adapter.py"], cwd=gen, env=env, text=True,
                          input=json.dumps(public_input(job)), capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stderr[-1000:])
    response = json.loads(proc.stdout)
    gen_end = CLOCK()
    candidates = response["claims"]
    if not isinstance(candidates, dict) or candidates.keys() - {c["id"] for c in claims}:
        raise ValueError("Unknown claim IDs")
    rows = {}
    for c in claims:
        k = c["id"]
        proposal = candidates.get(k, {})
        row = rows[k] = dict(proposal=proposal, ok=False)
        if track == "correspondence":
            row.update(label=c["matches"], ok=proposal.get("matches") is c["matches"])
            continue
        if track in ("translation", "paper"):
            row["defeq"] = defeq(proposal.get("statement"), c["reference"])
            if track == "translation":
                row["ok"] = row["defeq"]
                continue
        proof = proposal.get("proof")
        row["eligible"] = (row.get("defeq", True) and isinstance(proof, list) and
                           0 < len(proof) <= 1024 and all(map(safe, proof)))
    if proofs:
        audit_proofs(pkg, rows, locks)
    elapsed = CLOCK()-started
    return dict(rows=rows, locks=locks, gate_s=gen_start-started, generation_s=gen_end-gen_start,
                verification_s=elapsed-(gen_end-started), measured_s=elapsed, usage=usage(response))


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()/"verifier"))
    job = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as tmp:
        data = supervise(job, Path.cwd()/"generator", Path(tmp)/"audit")
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    own = resource.getrusage(resource.RUSAGE_SELF)
    data["cpu_s"] = sum(r.ru_utime + r.ru_stime for r in (children, own))
    data["peak_process_rss_kib"] = max(children.ru_maxrss, own.ru_maxrss)
    print(json.dumps(data, ensure_ascii=False, allow_nan=False))
