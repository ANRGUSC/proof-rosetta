"""Source lookup positive controls, never supplied to blind generation."""
import argparse
import json
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-proof-atlas/scripts"))
from premises import Index

QUERIES = {
    "Nat.add_comm": "(n m : Nat) : n + m = m + n",
    "BlockHierarchy.Recurrence.split_mass":
        "(p z : ℝ) (ys : List Bool) : mass p z (ys++[false])+mass p z (ys++[true])=mass p z ys",
    "Int.sq_nonneg": "(z : Int) : 0 ≤ z ^ 2",
    "integral_radMeasure": "(f : Bool → ℝ) : ∫ b, f b ∂radMeasure = (f true + f false) / 2",
    "Nat.pow_le_pow_right": "{n : Nat} (hx : n > 0) {i : Nat} : ∀ {j}, i ≤ j → n^i ≤ n^j",
}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", type=Path)
    p.add_argument("roots", nargs="+", type=Path)
    args = p.parse_args()
    if args.index.exists():
        p.error("Supply an unused path for a cold source index")
    start = time.perf_counter()
    db = Index(args.index)
    count = db.refresh(args.roots)
    cold = time.perf_counter()-start
    start = time.perf_counter()
    changed = db.refresh(args.roots)
    warm = time.perf_counter()-start
    probes = {}
    for name, query in QUERIES.items():
        start = time.perf_counter()
        hits = db.find(query)
        probes[name] = dict(seconds=time.perf_counter()-start, candidates=[h["name"] for h in hits])
    print(json.dumps(dict(files=count, declarations=db.db.execute("SELECT count(*) FROM lemmas").fetchone()[0],
                          index_bytes=args.index.stat().st_size, cold_s=cold, refresh_s=warm,
                          refreshed=changed, probes=probes), indent=2))
