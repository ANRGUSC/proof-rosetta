"""Make public numerical summaries from private premise runs, without weights or target lists."""
import argparse
import json
from pathlib import Path
from statistics import mean
from semantic_retrieval import stats, contains


def aggregate(data, boost):
    """Check leakage invariants and recompute the reported metrics before releasing totals."""
    if data["dictionary"] != boost["dictionary"]:
        raise ValueError("Different candidate dictionaries")
    train, rows = data["model"]["targets"], data["rows"]
    if not (len(train) == data["train_n"] and len(rows) == len(boost["rows"]) == data["dev_n"]):
        raise ValueError("Incomplete paired run")
    if not all(contains(data["train_modules"], t[1]) for t in train):
        raise ValueError("Unexpected training module")
    if any(contains(data["train_modules"], r["module"]) for r in rows):
        raise ValueError("Module leakage")
    fingerprints = [t[2] for t in train] + [r["query"] for r in rows]
    if len(set(fingerprints)) != len(fingerprints):
        raise ValueError("Duplicate query")
    for base, extra in zip(rows, boost["rows"]):
        if base["name"] != extra["name"] or not base["labels"]:
            raise ValueError("Unpaired evaluation")
        base["arms"].update(extra["arms"])
    for arm, reported in dict(data["summary"], **boost["summary"]["all"]["scores"]).items():
        scores = [stats(r["labels"], r["arms"][arm]["names"]) for r in rows]
        for metric in scores[0]:
            if abs(mean(s[metric] for s in scores)-reported[metric]) > 1e-9:
                raise ValueError(f"Mismatch in {arm} {metric}")
    public = {k:data[k] for k in ("seed","train_n","dev_n","dev_modules","count","source_count",
              "index_s","index_bytes","training_s","lexical_s","lexical_bytes","python_peak_rss_kib",
              "lean_peak_rss_kib","summary","outside_data") if k in data}
    return public, {k:boost[k] for k in ("summary","training_s","peak_rss_kib")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("retrieval",type=Path)
    parser.add_argument("boosted",type=Path)
    parser.add_argument("directory",type=Path)
    args = parser.parse_args()
    reports = aggregate(json.loads(args.retrieval.read_bytes()),json.loads(args.boosted.read_bytes()))
    args.directory.mkdir(parents=True,exist_ok=True)
    for name, report in zip(("semantic","semantic_boost"),reports):
        with (args.directory/(name+".json")).open("x") as f:
            print(json.dumps(report,indent=2), file=f)
