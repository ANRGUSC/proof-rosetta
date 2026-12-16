"""Intention-to-treat paper-level comparisons, with family-cluster resampling."""
from collections import Counter, defaultdict
import random
from statistics import fmean, median

from worker import USAGE


def scored(job, result):
    track, case = job["track"], job["case"]
    rows = result.get("rows", {})
    n = len(case["claims"])
    good = sum(r["ok"] for r in rows.values())
    success = int(good == n)
    used = {d for r in rows.values() if r["ok"] for d in r.get("used", [])}
    row = dict(fraction=good/n, all_assigned=success, solved=good, assigned=n,
               wall_s=result["wall_s"], capped_s=result["wall_s"] if success else job["timeout_s"],
               proof_bytes=sum(r.get("proof_bytes", 0) for r in rows.values()),
               reused_prerequisites=len(used), cpu_s=result.get("cpu_s"),
               peak_process_rss_kib=result.get("peak_process_rss_kib"),
               generation_s=result.get("generation_s"), verification_s=result.get("verification_s"),
               gate_s=result.get("gate_s"), status=result["status"],
               **{k: result.get("usage", {}).get(k) for k in USAGE})
    # All claims locked or generated only measures mechanical closure. Never
    # manufacture manuscript review, proof correspondence or witness evidence.
    if track == "correspondence":
        confusion = Counter()
        for c in case["claims"]:
            pred = rows.get(c["id"], {}).get("proposal", {}).get("matches")
            label = c["matches"]
            if type(pred) is not bool:
                confusion["abstain_positive" if label else "abstain_negative"] += 1
            else:
                confusion[{(True, True): "tp", (False, True): "fp", (False, False): "tn",
                           (True, False): "fn"}[label, pred]] += 1
        row["confusion"] = confusion
    return row


def by_arm(rows):
    data = list(rows.values())
    out = dict(trials=len(rows), papers=len({k[1] for k in rows}),
               families=len({k[0] for k in rows}), status=dict(Counter(r["status"] for r in data)),
               macro_success=fmean(r["fraction"] for r in data),
               complete_papers=None, human_faithfulness=None)
    for key in ("assigned", "solved", "all_assigned", "proof_bytes", "reused_prerequisites", *USAGE):
        out[key] = sum(r[key] for r in data) if all(r[key] is not None for r in data) else None
    for key in ("wall_s", "capped_s", "cpu_s", "generation_s", "verification_s", "gate_s"):
        out["median_"+key] = median(r[key] for r in data) if all(r[key] is not None for r in data) else None
    peak = [r["peak_process_rss_kib"] for r in data]
    out["max_process_rss_kib"] = max(peak) if None not in peak else None
    if "confusion" in data[0]:
        m = sum((r["confusion"] for r in data), Counter())
        negatives = m["tn"] + m["fp"] + m["abstain_negative"]
        out.update(confusion=dict(m), false_accept_rate=m["fp"]/negatives if negatives else None,
                   coverage=1-(m["abstain_negative"]+m["abstain_positive"])/out["assigned"])
    return out


def paired(left, right):
    if not left or left.keys() != right.keys():
        raise ValueError("Missing pairs")
    groups = defaultdict(list)
    joint = []
    for k in sorted(left):
        a, b = left[k], right[k]
        groups[k[0]].append((b["fraction"]-a["fraction"], b["all_assigned"]-a["all_assigned"],
                              a["capped_s"], b["capped_s"]))
        if a["all_assigned"] and b["all_assigned"]:
            joint.append(a["wall_s"]/b["wall_s"])

    # Every paper receives equal weight. Repetitions stay attached to papers.
    totals = [tuple(sum(col) for col in zip(*v)) + (len(v),) for v in groups.values()]

    def measure(sample):
        fraction, complete, old, new, n = map(sum, zip(*sample))
        return fraction/n, complete/n, old/new

    keys = ("macro_success_delta", "all_assigned_delta", "capped_speedup")
    out = dict(zip(keys, measure(totals)))
    out.update(joint_successes=len(joint), median_joint_speedup=median(joint) if joint else None,
               independent_families=len(groups), ci95=None)
    if len(groups) >= 10:
        rng = random.Random(20261216)
        draws = [measure(rng.choices(totals, k=len(totals))) for _ in range(10000)]
        out["ci95"] = {k: [v[249], v[9749]] for k, v in zip(keys, map(sorted, zip(*draws)))}
    return out


def summarize(suite, trials):
    output = {}
    for track, arms in suite["tracks"].items():
        groups = {a["id"]: {} for a in arms}
        for job, result in trials:
            if job["track"] != track:
                continue
            case = job["case"]
            key = case["family"], case["id"], job["repeat"]
            groups[job["arm"]["id"]][key] = scored(job, result)
        base = arms[0]["id"]
        output[track] = dict(arms={k: by_arm(v) for k, v in groups.items()}, baseline=base,
                             paired={k: paired(groups[base], v) for k, v in groups.items() if k != base})
    return output
