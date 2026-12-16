"""Audit frozen arms and screen future hidden datasets for cross-split formula collisions."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from evaluate import HERE, corpus, digest, parse, score
from correspondence.compare import norm


# Ordered by exposure. A formula on either side can contaminate a later study.
FROZEN = {
    "blind": ("challenge", "blind-v1", "7d367b98d05cbfc0690cba105004f3f5126ff7a41527a189aac2d52022e28b75"),
    "prospective": ("prospective", "prospective", "985c90b330fb2871cbf5d6a060bae5fd5563d0cc03822eba7ead3e8ff93c7464"),
    "hard": ("hard-blind", "hard-blind", "c18715a28669ee4f52faa5436a8cbaf3f02ef8d50438d3e4c55228ba0e6b2e12"),
}


def fingerprint(text):
    c = parse(text)
    key = (c.prefix, norm(c.guard,c.domain), norm(c.output,c.domain))
    return digest(json.dumps(key).encode())


def screen(rows, seen):
    additions = defaultdict(set)
    excluded = {}
    for i,row in enumerate(rows):
        for side in ("reference","candidate"):
            key = fingerprint(row[side])
            if key in seen:
                excluded.setdefault(i,[]).append(dict(side=side,prior=seen[key]))
            additions[key].add(i)
    return additions,excluded


def checks(rows, report):
    if digest(json.dumps(rows,sort_keys=True).encode()) != report["dataset_sha256"]:
        raise ValueError("results are for a different dataset")
    ids = [i for b in report["kernel_batches"] for i in b["ids"]]
    if len(set(ids)) != len(ids) or len(ids) != report["formal_pair_certificates"]:
        raise ValueError("invalid replay coverage")
    decisions = {o["id"]: o.get("decision","defer") for o in report["observations"]}
    if set(decisions) != set(range(len(rows))) or not set(ids) <= decisions.keys():
        raise ValueError("missing or unknown decisions")
    arm = ["flag" if decisions[i] == "flag" else "pass" if i in ids else "defer"
           for i in range(len(rows))]
    arm = [d if i in ids else "defer" for i,d in enumerate(arm)]
    if score([r["drift"] for r in rows],arm) != report["metrics"]["kernel"]:
        raise ValueError("published counts do not reconstruct")
    return arm


def audit(future=None):
    seen, findings, labels, predictions = {}, {}, [], []
    for name in ("historical","mutations","transfer",*FROZEN):
        rows = list(getattr(corpus,name)())
        keys,excluded = screen(rows,seen)
        seen.update({k:[name,min(v)] for k,v in keys.items()})
        if name not in FROZEN:
            continue
        file, run, commitment = FROZEN[name]
        if digest((HERE/(file+".json")).read_bytes()) != commitment:
            raise ValueError("challenge commitment mismatch")
        decisions = checks(rows,json.loads((HERE/"results"/(run+".json")).read_bytes()))
        retained = [i for i in range(len(rows)) if i not in excluded]
        lab = [rows[i]["drift"] for i in retained]
        pred = [decisions[i] for i in retained]
        findings[name] = dict(excluded=excluded, retained=len(retained), metrics=score(lab,pred))
        labels += lab
        predictions += pred
    if future:
        # No prompts, labels, formulas or solutions enter the printed screening report.
        raw = future.read_bytes()
        rows = json.loads(raw)
        keys,excluded = screen(rows,seen)
        repeats = [sorted(v) for v in keys.values() if len(v)>1]
        return dict(sha256=digest(raw),size=len(rows),excluded=excluded,within_cohort=repeats,
                    disjoint=not excluded and not repeats)
    metrics = score(labels,predictions)
    del metrics["hypothetical_iid_fa_upper95"]  # Different versions and non-IID cohorts.
    return dict(cohorts=findings, pooled_descriptive=metrics)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--screen", type=Path, help="Run in the data curator's environment before freezing")
    args = cli.parse_args()
    result = audit(args.screen)
    print(json.dumps(result,indent=2))
    if args.screen and not result["disjoint"]:
        raise SystemExit(1)
