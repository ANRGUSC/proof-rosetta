"""Generate new scripts from the fixed, public development inputs. Linux, Python >=3.9."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import subprocess
import sys
import tempfile
from time import perf_counter as now

import claims
import probes

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = {"interactive": "706a99cf69746883e885e51cb51ec18950c9d4ca",
            "adaptive": "cb65bc73406d912baced0e2b7a6737fe84a9679c",
            "portfolio": "cb65bc73406d912baced0e2b7a6737fe84a9679c"}
ARMS = [*VERSIONS, "grind", "revised", "structural", "lexical", "semantic", "batched", "batched-semantic"]
BASE = ["rfl", "assumption", "simp", "decide", "omega", "grind"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def setup(tmp, arm):
    scripts = ROOT/"build-proof-atlas"/"scripts"
    if arm in VERSIONS:
        # Read only the Python/Lean helpers of the requested revision, no result files.
        scripts = tmp/"old"
        scripts.mkdir()
        prefix = "build-proof-atlas/scripts"
        rev = VERSIONS[arm]
        paths = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", rev, prefix],
                                        cwd=ROOT, text=True).splitlines()
        for path in paths:
            (scripts/Path(path).name).write_bytes(subprocess.check_output(
                ["git", "show", rev+":"+path], cwd=ROOT))
    sys.path.insert(0, str(scripts))
    return {p.name: digest(p.read_bytes()) for p in sorted(scripts.glob("*"))
            if p.suffix in {".py", ".lean"}}


def generate(arm, session, headers, idx):
    if arm == "interactive":
        out = []
        for header in headers:
            proof = None
            for j, tactic in enumerate(BASE, 1):
                result = session.check(f"import Std\n{header} := by\n  {tactic}\n")
                if not any(d["severity"] == 1 for d in result["diagnostics"]):
                    proof = [tactic]
                    break
            out.append(dict(proof=proof, attempts=j))
        return out
    from proof_search import search, sweep
    if arm == "grind":
        return sweep(session, headers, menus=[["grind"] for h in headers])
    rows = (sweep(session, headers, heartbeats=10000) if arm.startswith("batched")
            else sweep(session, headers))
    failures = [i for i, row in enumerate(rows) if not row["proof"]]
    todo = [headers[i] for i in failures]
    if arm.startswith("batched") and failures:
        from proof_search import batch_refine
        second = batch_refine(session, todo, index=idx)
    elif arm == "portfolio":
        second = [search(session, h) for h in todo]
    elif arm in ("structural", "semantic", "lexical") and failures:
        from proof_search import refine
        second = refine(session, todo, index=idx)
    else:
        return rows
    for i, item in zip(failures, second):
        item["attempts"] += rows[i]["attempts"]
        rows[i] = item
    return rows


def verify(root, rows):
    # Fresh process. If a batch fails, bisect and retry to isolate every rejected proposal.
    sys.path.insert(0, str(ROOT/"build-proof-atlas"/"scripts"))
    from audit_lean import axiom_report
    lines, owner = ["import Std"], {}
    for i, row in enumerate(rows):
        begin = len(lines)+1
        lines += [row["header"]+" := by", *["  "+t for t in row["proof"]],
                  'example : '+row['type']+' := '+row['decl'], '#print axioms '+row['decl']]
        owner.update((j, i) for j in range(begin, len(lines)+1))
    source = "\n".join(lines)+"\n"
    proc = subprocess.run(["lake", "env", "lean", "--stdin"], cwd=root, input=source,
                          text=True, capture_output=True, timeout=300)
    try:
        if proc.returncode or re.search(r"\b(?:warning|error):", proc.stdout+proc.stderr):
            raise ValueError((proc.stdout+proc.stderr)[:650])
        reports = [axiom_report(proc.stdout, row["decl"]) for row in rows]
    except ValueError as ex:
        # Remove diagnostics with a clear location in one pass, then resubmit
        # the entire remainder for an independent clean check. Otherwise bisect.
        bad = {}
        for m in re.finditer(r"(?m)^<stdin>:(\d+):\d+: (warning|error): .*$", proc.stdout):
            if int(m[1]) in owner:
                bad[owner[int(m[1])]] = m[0][:500]
        if bad:
            for i, reason in bad.items():
                rows[i]["rejected"] = reason
            clean = [r for i,r in enumerate(rows) if i not in bad]
            return verify(root, clean) if clean else []
        if len(rows) > 1:
            k = len(rows)//2
            return verify(root, rows[:k]) + verify(root, rows[k:])
        if not rows:
            raise
        rows[0]["rejected"] = str(ex)[:650]
        return []
    for row, axioms in zip(rows, reports):
        row.update(verified=True, axioms=axioms)
    return [digest(source.encode())]


def run(tmp, arm, dataset, index):
    scripts = setup(tmp, arm)
    from draft_lean import Session
    items = claims.cases() if dataset == "claims" else probes.cases()
    headers = [f"theorem prTrial{i} {b} : {p}" for i, (_, b, p) in enumerate(items)]
    version = subprocess.check_output(["lean", "--version"], text=True).strip()
    root = tmp/"package"
    root.mkdir()
    (root/"lean-toolchain").write_text("leanprover/lean4:v"+version.split()[2].strip(","))
    (root/"lakefile.toml").write_text('name = "Trial"\n')
    subprocess.run(["lake", "update"], cwd=root, check=True)
    started = now()
    session = Session(root, "Trial", timeout=300)
    try:
        session.check("import Std\nexample : True := by trivial\n")
        warm = now()
        results = generate(arm, session, headers, index)
        end = now()
    finally:
        session.close()
    rows = []
    for i, ((name, b, p), header, result) in enumerate(zip(items, headers, results)):
        row = {k: result[k] for k in ("proof", "attempts", "strategy", "retrieval",
                                     "premise_count") if k in result}
        row.update(id=name, decl=f"prTrial{i}", header=header, verified=False,
                   type=("∀ "+re.sub(r"\((h|hn|k) : (?=[a-z]+ ∣|x ∈|0 <|m <|x >)", "(_ : ", b)+", " if b else "")+p)
        rows.append(row)
        print(arm, name, row["proof"], flush=True)
    assert len(rows) == len(items)
    readings_lock = None
    if dataset == "claims":
        from claims.check import readings, READINGS_LOCK
        readings_lock = READINGS_LOCK
        expected = readings()
        for row in rows:
            row["type"] = expected[row["id"]]
    ready = now()
    hashes = verify(root, [r for r in rows if r["proof"]])
    finish = now()
    usage = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return dict(arm=arm, dataset=dataset, readings_lock=readings_lock, revision=VERSIONS.get(arm), script_hashes=scripts,
                input_sha256=claims.LOCK if dataset=="claims" else digest(Path(probes.__file__).read_bytes()),
                index_sha256=digest(index.read_bytes()) if index else None,
                lean=version, python=platform.python_version(), lean_threads=os.getenv("LEAN_NUM_THREADS"),
                setup_s=warm-started, search_s=end-warm, verify_s=finish-ready,
                cold_total_s=finish-started, warm_total_s=end-warm+finish-ready,
                cpu_s=sum(u.ru_utime+u.ru_stime for u in usage),
                max_process_rss_kib=max(u.ru_maxrss for u in usage),
                wire_sent_bytes=getattr(session, "sent_bytes", None), assembly_hashes=hashes,
                llm_calls=0, input_tokens=0, output_tokens=0, model_cost_usd=0, interventions=0,
                verified=sum(r["verified"] for r in rows), attempts=sum(r["attempts"] for r in rows),
                proof_bytes=sum(len("\n  ".join(r["proof"]).encode()) for r in rows if r["verified"]),
                rows=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("arm", choices=ARMS)
    p.add_argument("--dataset", choices=["claims", "probes"], default="claims")
    p.add_argument("--index", type=Path)
    a = p.parse_args()
    if (a.arm in ("semantic", "lexical", "batched-semantic")) != bool(a.index):
        p.error("Only retrieval arms require --index")
    if a.output.exists():
        p.error("select an unused output")
    with tempfile.TemporaryDirectory() as tmp:
        report = run(Path(tmp), a.arm, a.dataset, a.index)
    print({k:v for k,v in report.items() if k not in ("rows","script_hashes")})
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("x") as fp:
        print(json.dumps(report, ensure_ascii=False, indent=2), file=fp)
