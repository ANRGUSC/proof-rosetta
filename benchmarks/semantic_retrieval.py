"""Core library development diagnostic. Never run on the paper holdout."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import log2
from pathlib import Path
import random
import resource
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build-proof-atlas/scripts"))
from premises import Index, shape, features
from semantic import (FEATURES, PRIOR, SemanticIndex, contains, create, export, key, read_export,
                      save_model, train, usable_queries)

DICTIONARY = ["Init.Data.Nat", "Init.Data.Int", "Init.Data.List"]
TRAIN = ["Std.Data.DTreeMap", "Std.Data.DHashMap"]
KS = (1, 5, 10, 20)
SEED = 341


def file_hash(path):
    digest = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stats(labels, prediction):
    """Direct reference relevance only. No substitute routes are credited."""
    result = {}
    for k in KS:
        ranks = [i+1 for i, name in enumerate(prediction[:k])
                 if name in labels and name not in prediction[:i]]
        result[f"recall@{k}"] = len(ranks)/len(labels)
        result[f"precision@{k}"] = len(ranks)/k
        result[f"complete@{k}"] = int(len(ranks) == len(labels))
        result[f"ndcg@{k}"] = sum(1/log2(1+r) for r in ranks) / sum(
            1/log2(2+i) for i in range(min(k, len(labels))))
    result["mrr@20"] = 1/min(ranks) if ranks else 0
    return result


def summarize(rows, reference="lexical"):
    names = list(rows[0]["arms"])
    data = defaultdict(list)
    for row in rows:
        for name in names:
            data[name].append(stats(row["labels"], row["arms"][name]["names"]))
    report = {}
    cluster = defaultdict(list)
    for i, row in enumerate(rows):
        cluster[row["module"]].append(i)
    groups = list(cluster.values())
    for name in names:
        scores = data[name]
        times = [row["arms"][name]["ms"] for row in rows]
        report[name] = {k: statistics.mean(x[k] for x in scores) for k in scores[0]}
        report[name].update(median_ms=statistics.median(times), mean_ms=statistics.mean(times))
        # Paired cluster bootstrap. Resample modules, retaining all paired queries within each.
        rng = random.Random(SEED)
        diff = [r["recall@10"] - b["recall@10"] for r, b in zip(scores, data[reference])]
        estimates = sorted(sum(diff[i] for g in pick for i in g) / sum(map(len, pick))
                           for pick in (rng.choices(groups, k=len(groups)) for _ in range(2000)))
        report[name]["delta_recall@10_vs_" + reference] = [statistics.mean(diff), estimates[49], estimates[1949]]
    return report


def sensitivity(rows):
    """Retain a stricter slice outside the data structures and internal helper namespaces."""
    groups = {"all": rows, "outside_data": [r for r in rows if not r["module"].startswith(
        ("Std.Data.", "Std.Internal."))]}
    report = {}
    for name, subset in groups.items():
        if not subset:
            continue
        scores = summarize(subset)
        if "source" in scores:
            source = summarize(subset, reference="source")
            for arm, values in scores.items():
                values["delta_recall@10_vs_source"] = source[arm]["delta_recall@10_vs_source"]
        report[name] = dict(n=len(subset), modules=len({row["module"] for row in subset}), scores=scores)
    return report


def lexical_copy(db, path):
    """The old ranker, supplied identical declarations, notation and exact references."""
    old = Index(path)
    known = {n for (n,) in db.db.execute("SELECT name FROM semantic_decls")}
    with old.db:
        for n, m, sig, refs in db.db.execute("SELECT name,module,sig,refs FROM semantic_decls ORDER BY rowid"):
            old.db.execute("INSERT INTO lemmas VALUES (?,?,?,?,?,?,?,?)",
                           (n, " ".join(features(sig.rsplit(":", 1)[-1])), " ".join(features(sig)),
                            " ".join(r for r in json.loads(refs) if r in known), shape(sig), sig, m, 0))
    return old


def run(work, out, raw, limit, source):
    work.mkdir(exist_ok=False)
    metadata = dict(lean="pre-exported", modules=["Init", "Std"], imports=["Std"])
    if raw is None:
        raw = work/"full.jsonl"
        t = time.perf_counter()
        metadata = export(raw, ["Std"], ["Init", "Std"], bare=True)
        metadata["lean_export_s"] = time.perf_counter()-t
    metadata["sha256"] = file_hash(raw)
    info = dict(seed=SEED, features=FEATURES, prior=PRIOR, train_modules=TRAIN,
                dictionary_modules=DICTIONARY, export=metadata)
    t = time.perf_counter()
    path = work/"dictionary.sqlite"
    manifest = create(path, (r for r in read_export(raw) if contains(DICTIONARY, r[1])), metadata)
    info.update(index_s=time.perf_counter()-t, dictionary=manifest["digest"], count=manifest["count"],
                index_bytes=path.stat().st_size)
    db = SemanticIndex(path)
    t = time.perf_counter()
    old = lexical_copy(db, work/"lexical.sqlite")
    info.update(lexical_s=time.perf_counter()-t, lexical_bytes=(work/"lexical.sqlite").stat().st_size)
    fit_rows = (r for r in read_export(raw) if contains(TRAIN, r[1]))
    learn = sorted(usable_queries(db, fit_rows), key=lambda q: key(q[0]))[:limit*2]
    dev_rows = (r for r in read_export(raw) if r[1].startswith("Std.") and not contains(TRAIN, r[1]))
    dev = sorted(usable_queries(db, dev_rows, {key(tuple(q[3])) for q in learn}),
                 key=lambda q: key(q[0]))[:limit]
    if not dev or not learn or not {key(tuple(q[3])) for q in dev}.isdisjoint(
            key(tuple(q[3])) for q in learn):
        raise ValueError("Empty or overlapping partitions")
    info.update(train_n=len(learn), dev_n=len(dev), dev_modules=len({q[1] for q in dev}))
    print("dictionary, train, dev", info["count"], len(learn), len(dev), flush=True)
    t = time.perf_counter()
    model = train(db, learn, seed=SEED, transfer=True)
    info.update(training_s=time.perf_counter()-t, model={k:v for k,v in model.items() if k!="analogues"})
    db.close()
    save_model(path, model)
    db = SemanticIndex(path)
    other = train(db, learn, seed=SEED, sampling="random")
    hard = train(db, learn, seed=SEED, sampling="hard")
    info["hard_negative_weights"] = hard["weights"]
    info["random_negative_weights"] = other["weights"]
    arms = dict(lexical=lambda x, s: old.find(s, max(KS)),
                structure=lambda x, s: db.rank(x, s, max(KS), graph=False, weights=PRIOR, transfer=False),
                graph=lambda x, s: db.rank(x, s, max(KS), weights=PRIOR, transfer=False),
                learned_random=lambda x, s: db.rank(x, s, max(KS), weights=other["weights"], transfer=False),
                learned_hard=lambda x, s: db.rank(x, s, max(KS), weights=hard["weights"], transfer=False),
                learned=lambda x, s: db.rank(x, s, max(KS), transfer=False),
                transfer=lambda x, s: db.rank(x, s, max(KS), transfer=True))
    if source:
        original = Index(source, readonly=True)
        arms["source"] = lambda x, s: original.find(s, max(KS))
        info["source_count"] = original.db.execute("SELECT count(*) FROM lemmas").fetchone()[0]
    rows = []
    for i, (name, module, sig, xs, labels) in enumerate(dev):
        run = dict(name=name, module=module, query=key(tuple(xs)), labels=labels, arms={})
        order = list(arms)
        n = i % len(order)
        for arm in order[n:] + order[:n]:
            t = time.perf_counter()
            result = arms[arm](xs, sig)
            run["arms"][arm] = dict(names=[r["name"] for r in result], ms=round(1000*(time.perf_counter()-t), 3))
        rows.append(run)
    sensitivity_report = sensitivity(rows)
    info["summary"] = sensitivity_report["all"]["scores"]
    info["outside_data"] = sensitivity_report.get("outside_data")
    info["rows"] = rows
    info["python_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    info["lean_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss if "lean_export_s" in metadata else None
    print(json.dumps(info["summary"], indent=2))
    with open(out, "x") as f:
        json.dump(info, f, default=str, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--export", type=Path)
    cli.add_argument("--limit", type=int, default=240)
    cli.add_argument("--source", type=Path, help="Optional matching source Index for an additional arm")
    args = cli.parse_args()
    run(args.work, args.out, args.export, args.limit, args.source)
