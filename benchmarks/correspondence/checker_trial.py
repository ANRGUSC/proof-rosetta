"""Reproduce the standalone four-pair fresh check. Optional Lake multi-kernel checks fail closed."""
import argparse
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"build-proof-atlas/scripts"))
from correspondence.language import parse
from correspondence.kernel import generate,header,try_domain,program_digest
from correspondence.compare import compare
from verify_ci import run_lake_paranoid

PIN = "leanprover/lean4:v4.36.0"
ROOTS = ["RCase0.drift0","RCase0.paperText","RCase1.restrictedBridge","RCase2.drift0","RCase3.bridge"]


def source():
    s = header(controlled=True)
    pairs = [
        ("∀ n : Nat, n < 4 → n ≤ 4","∀ n : Nat, n < 3 → n ≤ 4"),
        ("∀ n : Nat, 0 < n → n ≤ 1","∀ n : Int, 0 < n → n ≤ 1"),
        ("∀ a b d : Int, (5*a + 6*b)^2 ≤ 61*d^2","∀ a b d : Int, (5*a + 6*b)^2 ≤ 61*d^2+1"),
        ("∀ n : Nat, ∃ k : Nat, n < k","∀ n : Nat, ∃ k : Nat, k > n"),
    ]
    for i,(a,b) in enumerate(pairs):
        a,b = parse(a),parse(b)
        decision = compare(a,b)
        s += generate(i,a,b,decision,controlled=True,domain=try_domain(decision))[0]
    return s


def main(package, paranoid):
    env = dict(os.environ,ELAN_TOOLCHAIN=PIN)
    body = source()
    (package/"lean-toolchain").write_text(PIN+"\n")
    (package/"lakefile.toml").write_text('name = "Check"\n[[lean_lib]]\nname = "Evidence"\n')
    (package/"Evidence.lean").write_text(body,encoding="utf-8")
    for cmd in (["lake","update"],["lake","build","Evidence"],["lake","env","leanchecker","--fresh","Evidence"]):
        subprocess.run(cmd,env=env,cwd=package,check=True,stdout=sys.stderr)
    report = dict(pin=PIN,program_sha256=program_digest(body),fresh=True)
    if paranoid:
        report["kernels"] = run_lake_paranoid(package,["Evidence"],PIN,env,["lake"],
                                             declarations=ROOTS,receipt=report)
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--paranoid",action="store_true")
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp),cli.parse_args().paranoid)
