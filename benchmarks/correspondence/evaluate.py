"""Evaluate statements only. No labels, family names or benchmark proofs enter the checker."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"build-proof-atlas/scripts"))
import corpus
from correspondence.language import parse, from_english
from correspondence.compare import compare
from correspondence.kernel import generate, header, replay
from correspondence.repair import converge


def digest(data):
    return hashlib.sha256(data).hexdigest()


def interval95_upper(failures, n):
    """One-sided exact binomial upper limit, conditional on independent trials."""
    if n == 0:
        return None
    if failures == n:
        return 1.0
    if not failures:
        return -math.expm1(math.log(.05)/n)
    lo, hi = 0., 1.
    for _ in range(60):
        p = (lo+hi)/2
        mass = sum(math.exp(math.lgamma(n+1)-math.lgamma(j+1)-math.lgamma(n-j+1)
                            + j*math.log(p)+(n-j)*math.log1p(-p)) for j in range(failures+1))
        if mass < .05:
            hi = p
        else:
            lo = p
    return hi


def score(labels, predictions):
    c = Counter(zip(labels, predictions))
    tp, fp = c[True, "flag"], c[False, "flag"]
    fa, tn = c[True, "pass"], c[False, "pass"]
    pos, neg = sum(labels), len(labels)-sum(labels)
    return dict(flagged_drift=tp, flagged_control=fp, passed_control=tn, passed_drift=fa,
                deferred_drift=pos-tp-fa, deferred_control=neg-tn-fp,
                recall=tp/pos if pos else None, precision=tp/(tp+fp) if tp+fp else None,
                false_acceptance=fa/pos if pos else None, false_rejection=fp/neg if neg else None,
                control_coverage=tn/neg if neg else None, decided=(tp+fp+tn+fa)/len(labels),
                hypothetical_iid_fa_upper95=interval95_upper(fa, pos))


def paired(labels, base, new):
    # Pair on identical examples. An undecided example counts as not solved.
    delta = Counter((b == truth, x == truth) for b, x, truth in zip(base, new,
                    ["flag" if v else "pass" for v in labels]))
    wins, losses = delta[False, True], delta[True, False]
    return dict(gains=wins, losses=losses, tied=len(labels)-wins-losses)


def certify(rows, batches, failures):
    if not rows:
        return
    p, checks = header(), []
    for i, text, names in rows:
        p += text
        checks += names
    try:
        result = replay(p, checks, timeout=360)
    except ValueError as e:
        # Attribute diagnostics by source span. Replay every surviving theorem afresh.
        start, remaining = header().count("\n")+1, []
        if any(n < start for n in getattr(e, "lines", {})):
            raise  # The shared theory failed. No individual row can remedy this.
        for row in rows:
            i, source, _ = row
            stop = start + source.count("\n")
            errors = [msg for line, msg in getattr(e,"lines",{}).items() if start <= line < stop]
            if errors:
                failures[str(i)] = errors[0]
            else:
                remaining.append(row)
            start = stop
        if len(remaining) < len(rows):
            certify(remaining, batches, failures)
            return
        if len(rows) == 1:
            failures[str(rows[0][0])] = str(e)[:600]
            return
        half = len(rows)//2
        certify(rows[:half], batches, failures)
        certify(rows[half:], batches, failures)
    else:
        batches.append(dict(ids=[i for i, _, _ in rows], sha256=result["sha256"],
                            axioms=sorted(set(a for report in result["axioms"].values() for a in report))))


def run(split, *, lean=False, smt=False, size=80, limit=None):
    checker = {p.name:digest(p.read_bytes()) for p in sorted(
                    (HERE.parents[1]/"build-proof-atlas/scripts/correspondence").glob("*"))
                    if p.suffix in (".lean", ".py")}
    data = list(getattr(corpus, split)())[:limit]
    labels = [r["drift"] for r in data]
    arms = {k: [] for k in ("text", "alpha", "shape", "search", "combined")}
    observations, latencies, batches, failures, jobs = [], [], [], {}, []
    repaired, proof_tests = [], []
    start = time.perf_counter()
    for i, row in enumerate(data):
        ref, cand = row["reference"], row["candidate"]
        arms["text"].append("pass" if ref == cand else "flag")
        t = time.perf_counter_ns()
        try:
            a = from_english(row["paper"]) if split == "mutations" else parse(ref)
            b = parse(cand)
            d = compare(a, b, smt=smt)
        except ValueError as exc:
            for k in list(arms)[1:]:
                arms[k].append("defer")
            observations.append(dict(id=i, issue=str(exc)))
            continue
        latencies.append((time.perf_counter_ns()-t)/1e6)
        decision = {"different": "flag", "identical": "pass",
                    "normalized": "pass", "unresolved": "defer"}[d["status"]]
        arms["combined"].append(decision)
        arms["alpha"].append("pass" if a.lean() == b.lean() else "flag")
        arms["shape"].append("flag" if d["diagnostics"] else "pass")
        arms["search"].append("flag" if d["counterexamples"] else "defer")
        if decision == "flag":
            fixed, history = converge(a, b, smt=smt)
            if fixed and fixed.lean() == a.lean():
                repaired.append(i)
        if split == "mutations" and parse(ref) != a:
            raise AssertionError("corpus source inconsistency")
        if lean:
            snippet, names = generate(i, a, b, d)
            if split in ("blind", "prospective", "hard"):
                # Trusted benchmark inputs, screened by the closed parser above. Verify the
                # actual Lean expressions too, independently of tokenization and precedence.
                for side, raw in (("paper", ref), ("candidate", cand)):
                    name = f"{side}Original{i}"
                    snippet += (f"theorem {name} : close RCase{i}.{side} = ({raw}) := rfl\n"
                                f"#print axioms {name}\n")
                    names.append(name)
            # Separate proof of a corrupted target. Never available to the comparator.
            if split == "mutations" and i < 18*12 and row["family"] in {
                "extra", "upper-open", "lower-open", "empty", "missing-conjunct",
                "endpoint", "truncated", "tautology", "domain"}:
                snippet += f"theorem mutant{i} : {b.lean()} := by intros; omega\n#print axioms mutant{i}\n"
                names.append(f"mutant{i}")
                proof_tests.append(i)
            jobs.append((i, snippet, names))
        if split in ("historical", "blind", "prospective", "hard") or decision != ("flag" if labels[i] else "pass"):
            observations.append(dict(id=i, family=row["family"], decision=decision,
                                     examples=d["counterexamples"], issues=d["diagnostics"],
                                     concerns=d["concerns"], tested=d["tested"]))
    compare_s = time.perf_counter()-start
    for j in range(0, len(jobs), size):
        certify(jobs[j:j+size], batches, failures)
        print(f"{split} {min(j+size,len(jobs))}/{len(jobs)}, {len(failures)} replay failures",
              file=sys.stderr, flush=True)
    elapsed = time.perf_counter()-start
    if lean:
        arms["kernel"] = [("defer" if str(i) in failures else ("pass" if v == "defer" and any(i in b["ids"] for b in batches) else v)) for i, v in enumerate(arms["combined"])]
    primary = arms["kernel" if lean else "combined"]
    return dict(split=split, count=len(data), drift=sum(labels),
                dataset_sha256=digest(json.dumps(data, sort_keys=True).encode()),
                checker_sha256=checker,
                smt=smt, metrics={k:score(labels, arm) for k, arm in arms.items()},
                paired_vs_final={k:paired(labels, arm, primary) for k, arm in arms.items()},
                exact_repairs=sum(labels[i] for i in repaired), spurious_repairs=sum(not labels[i] for i in repaired),
                observations=observations, kernel_batches=batches, kernel_failures=failures,
                mutant_proofs=sum(str(i) not in failures for i in proof_tests),
                formal_pair_certificates=sum(len(b["ids"]) for b in batches),
                compare_and_repair_s=compare_s, total_s=elapsed, median_pair_ms=statistics.median(latencies),
                p95_pair_ms=sorted(latencies)[int(.95*len(latencies))],
                inference=dict(calls=0, tokens=0, model_fees_usd=0))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("split", choices=["historical", "mutations", "transfer", "blind", "prospective", "hard"])
    cli.add_argument("output", type=Path)
    cli.add_argument("--lean", action="store_true")
    cli.add_argument("--smt", action="store_true")
    cli.add_argument("--limit", type=int)
    args = cli.parse_args()
    with args.output.open("x") as f:
        result = run(args.split, lean=args.lean, smt=args.smt, limit=args.limit)
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
        print(result["metrics"], result["total_s"])
