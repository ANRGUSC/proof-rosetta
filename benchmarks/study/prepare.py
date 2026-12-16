"""Use the 29 frozen Std fragments as input to the full two-gate proof track."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent))
from claims import LOCK, records
from claims.check import check_types, READINGS_LOCK


def configuration(shared=False):
    suite = json.loads((HERE/"pilot.json").read_text())
    proof = suite["tracks"]["proof"]
    proof.extend([
        dict(id="current-sweep", mode="adaptive", commit="HEAD"),
        dict(id="current-refine", mode="external", adapter=str(HERE/"refinement.py"), commit="HEAD")
    ])
    suite.update(corpus="v1", tracks=dict(proof=proof), timeout_s=14400, cases=[], shared_audit=shared)
    groups = {}
    for r in records():
        paper = r["name"].split("_", 1)[0]
        claims = groups.setdefault(paper, [])
        claims.append(dict(id="c"+str(len(claims)+1), name=r["name"], manuscript=r["scope"],
                           source=r["source"], lines=r["lines"], span_sha256=r["span_sha256"],
                           reference=f"∀ {r['binders']}, {r['claim']}"))
    for paper, claims in groups.items():
        suite["cases"].append(dict(id=paper, scope="fragment", claims=claims,
                                   source=f"claims/dev.json {LOCK}, independent reading {READINGS_LOCK}"))
    return suite


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--shared-audit", action="store_true")
    parser.add_argument("--pilot-track", choices=["proof", "translation", "correspondence", "paper"])
    args = parser.parse_args()
    if args.pilot_track:
        if args.shared_audit and args.pilot_track != "proof":
            parser.error("Only proofs can share an audit")
        suite = json.loads((HERE/"pilot.json").read_text())
        suite["tracks"] = {args.pilot_track: suite["tracks"][args.pilot_track]}
        if args.shared_audit:
            suite.update(shared_audit=True, timeout_s=960)
    else:
        check_types()
        suite = configuration(args.shared_audit)
    with args.target.open("x") as f:
        print(json.dumps(suite, indent=2, ensure_ascii=False), file=f)
