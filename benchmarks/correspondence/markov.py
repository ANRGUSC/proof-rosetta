"""Replay the two blind readings against the frozen Markov inventory and revision."""
import argparse
from fractions import Fraction as Q
import hashlib
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"build-proof-atlas/scripts"))
import atlas
from correspondence import readers, workflow

REVISION = "43e9c0b1556e4fee4560b6154cd3cd470ec18f9f"


def maximum(i, flip, z):
    # Independent of the Lean signed-state recurrence. Enumerate full paths including next spin.
    result = []
    for y in product((-1,1), repeat=i-1):
        mass = moment = 0
        for x in product((-1,1), repeat=i):
            v = Q(1,2)
            for a,b,t in zip(x,x[1:],y):
                v *= (flip if a != b else 1-flip)*(1+a*t/z)/2
            mass += v
            moment += v*x[-1]
        if mass > 0:
            result.append(abs(moment/mass))
    return max(result)


def main(root, save):
    head = subprocess.check_output(["git","rev-parse","HEAD"], cwd=root, text=True).strip()
    if head != REVISION:
        raise ValueError("wrong Markov revision")
    rows = workflow.audit_project(root)
    filenames = dict(paper="paper-reading", lean="lean-reading", adversary="adversary")
    datasets = {k: (HERE/(f+".json")).read_bytes() for k,f in filenames.items()}
    readings = {k:json.loads(data) for k,data in datasets.items()}
    if set(readings["paper"]) != {k for k,d in rows.items() if d["binding"]["statement"]}:
        raise ValueError("wrong audit inventory")
    results = {}
    for k,d in rows.items():
        if not d["binding"]["statement"]:
            continue
        r = {side:dict(clauses=data[k]) for side,data in readings.items()}
        for side in ("paper","lean"):
            if set(r[side]["clauses"]) != set(readers.FIELDS):
                raise ValueError("incomplete reading")
        results[k] = dict(binding=d["binding"], paired_clauses=len(readers.matrix(r)),
                          leads=len(readings["adversary"][k]), reachable=len(d["reachable"]),
                          automatic_status=d["status"])
        if save:
            workflow.persist(root,k,dict(binding=d["binding"], phase="blind Markov review",
                                         readers=r, status="unresolved"))
    z = Q(1,5)
    h = [maximum(i,Q(7,15),z) for i in range(1,7)]
    restart = Q(1,15)*(1-z*h[4])/(z-h[4])
    assert h[1] > z > h[4] and h[5] != restart
    return dict(revision=head, inventory=len(rows), results=results, H=list(map(str,h)),
                restarted_H6=str(restart), sha256={k:hashlib.sha256(t).hexdigest() for k,t in datasets.items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("root",type=Path)
    cli.add_argument("--attach", action="store_true",help="Write the independent readings to a disposable checkout")
    args = cli.parse_args()
    print(json.dumps(main(args.root.resolve(), args.attach), indent=2))
