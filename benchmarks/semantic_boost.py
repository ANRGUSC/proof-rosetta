"""Optional boosted residual. Reuse the exact source export and supervised split from semantic_retrieval."""
import argparse
import json
from pathlib import Path
import resource
import time
from semantic_retrieval import SemanticIndex, read_export, sensitivity, key, file_hash
from semantic import fit_booster


def run(export, index, previous, output):
    baseline = json.loads(previous.read_text())
    if file_hash(export) != baseline["export"]["sha256"]:
        raise ValueError("Input export digest mismatch")
    db = SemanticIndex(index)
    if db.meta["digest"] != baseline["dictionary"] or db.meta["targets"] != baseline["model"]["targets"]:
        raise ValueError("Wrong dictionary or training split")
    train = {name: (mod, fp, labels) for name, mod, fp, labels in db.meta["targets"]}
    dev = {r["name"]: r for r in baseline["rows"]}
    inputs = {n: (mod, sig, xs) for n, mod, _, sig, xs, _, _, _ in read_export(export)
              if n in train or n in dev}
    examples = []
    for n, (module, fp, labels) in train.items():
        mod, sig, xs = inputs[n]
        if key(tuple(xs)) != fp or module != mod or n in dev:
            raise ValueError("Inconsistent training target")
        examples.append((n, mod, sig, xs, labels))
    started = time.perf_counter()
    db.booster = fit_booster(db, examples)
    seconds = time.perf_counter()-started
    rows = []
    for n, r in dev.items():
        mod, sig, xs = inputs[n]
        if key(tuple(xs)) != r["query"] or mod != r["module"]:
            raise ValueError("Inconsistent development target")
        result = {}
        for arm, transfer in (("boost", False), ("boost_transfer", True)):
            started = time.perf_counter()
            hits = db.rank(xs, sig, 20, transfer=transfer)
            result[arm] = dict(names=[h["name"] for h in hits], ms=round((time.perf_counter()-started)*1000, 3))
        reference = {a: v for a, v in r["arms"].items() if a in ("lexical", "source")}
        r["arms"] = dict(reference, **result)
        rows.append(dict(name=n, arms=result))
    summaries = sensitivity(list(dev.values()))
    for value in summaries.values():
        for a in ["source", "lexical"]:
            value["scores"].pop(a, None)
    data = dict(dictionary=baseline["dictionary"], training_s=seconds, model=db.booster, summary=summaries,
                rows=rows, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    with output.open("x") as f:
        json.dump(data, f, separators=(",", ":"))
        f.write("\n")
    print(json.dumps(summaries))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("export", "index", "previous", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    run(args.export, args.index, args.previous, args.output)
