"""Reconcile fixed inputs, scripts, independent checks and timing summaries. Trusted checkouts only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import statistics
import subprocess
import tempfile

import claims
from claims.check import readings, READINGS_LOCK
from compare import digest, verify, VERSIONS
import probes

ROOT = Path(__file__).resolve().parent/"results"/"comparison"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def validate(folder, replay=False):
    expected = readings()
    assemblies = {}
    stats = Counter()

    def record(ds, rows, hashes, count, nbytes):
        items = claims.cases() if ds == "claims" else probes.cases()
        require(len(rows) == len(items), "Missing trial input")
        solved = []
        for i, ((name, b, p), r) in enumerate(zip(items, rows)):
            header = f"theorem prTrial{i} {b} : {p}"
            ty = expected[name] if ds == "claims" else (
                "∀ "+re.sub(r"\((h|hn|k) : (?=[a-z]+ ∣|x ∈|0 <|m <|x >)", "(_ : ", b)+", " if b else "")+p
            require((r["id"],r["decl"],r["header"],r["type"]) == (name, f"prTrial{i}", header, ty), name)
            require(r["verified"] == bool(r["proof"]), f"Unexplained credit for {name}")
            if r["verified"]:
                solved.append({key:r[key] for key in ("header","decl","type","proof","axioms")})
        require(len(solved) == count and len(hashes) == 1, "Completion count or batch changed")
        require(sum(len("\n  ".join(r["proof"]).encode()) for r in solved)==nbytes, "Proof size mismatch")
        require(assemblies.setdefault(hashes[0], solved) == solved, "Inconsistent repeated assembly")
        stats["runs"] += 1
        stats["verified_instances"] += count

    for ds in ("claims", "probes"):
        for arm in ("interactive", "grind", "adaptive", "portfolio", "revised", "structural",
                    "lexical", "semantic", "batched", "batched-semantic", "batched-learned"):
            x = json.loads((folder/f"{ds}-{arm}.json").read_bytes())
            require(x["dataset"] == ds and x["revision"] == VERSIONS.get(arm), "Incorrect source")
            if ds == "claims":
                require(x["input_sha256"] == claims.LOCK and x["readings_lock"] == READINGS_LOCK, "Stale locks")
            else:
                require(x["input_sha256"] == digest(Path(probes.__file__).read_bytes()), "Stale probes")
            require(abs(x["search_s"]+x["verify_s"]-x["warm_total_s"]) < 1e-6, "Wrong warm time")
            record(ds, x["rows"], x["assembly_hashes"], x["verified"], x["proof_bytes"])
    for path in sorted(folder.glob("*crossover.json")):
        data = json.loads(path.read_bytes())
        require((data["inputs"], data["readings"], data["baseline"]) ==
                (claims.LOCK, READINGS_LOCK, VERSIONS["adaptive"]), "Crossover version mismatch")
        for trial in data["trials"]:
            key = trial["proposals_sha256"]
            rows = data["proposals"][key]
            require(digest(json.dumps(rows, sort_keys=True).encode()) == key, "Damaged proposals")
            require([r["id"] for r in rows if r["verified"]] == trial["solved"], "Wrong solved set")
            require(abs(trial["search_s"]+trial["check_s"]-trial["warm_s"]) < 1e-6, "Wrong paired time")
            record("claims", rows, trial["assemblies"], trial["verified"], trial["script_bytes"])
        require(set(data["summary"]) == {t["arm"] for t in data["trials"]}, "Missing arm")
        for arm, summary in data["summary"].items():
            trials = [t for t in data["trials"] if t["arm"] == arm]
            require(sorted(t["repeat"] for t in trials) == [0,1,2], "Incomplete crossover")
            for k in ("search_s","check_s","warm_s","verified","script_bytes"):
                require(statistics.median(t[k] for t in trials) == summary[k], "Wrong median")
            require(summary["stable"] == (len({tuple(t["assemblies"]) for t in trials})==1), "Stability")
    stats["unique_assemblies"] = len(assemblies)
    if replay:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"lean-toolchain").write_text("leanprover/lean4:v4.36.0")
            (root/"lakefile.toml").write_text('name = "Recheck"\n')
            subprocess.run(["lake","update"], cwd=root, check=True)
            for sha, rows in assemblies.items():
                proposals = [dict(r, verified=False, axioms=None) for r in rows]
                require(verify(root, proposals) == [sha], "Different or failed Lean assembly")
                require(all(p["verified"] and p["axioms"] == r["axioms"] for p,r in zip(proposals,rows)),
                        "Missing or changed axiom closure")
                stats["rechecked"] += 1
    return dict(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lean", action="store_true", help="Replay each unique trusted assembly in fresh Lean")
    args = parser.parse_args()
    print(json.dumps(validate(ROOT, args.lean)))
