"""Reproduce the expanded train/development acquisition and candidate screen."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from . import FREEZE_SHA256, ROOT, load
from .build import REPO
from .inventory import arxiv, expanded, process

SIGNALS = {
    "induction": re.compile(r"\binduct(?:ion|ive|ively)\b", re.I),
    "asymptotic": re.compile(r"\basymptotic\w*|\\(?:lim|infty)\b", re.I),
    "probability": re.compile(r"\b(?:probabilit(?:y|ies)|almost surely|stochastic|random)\b|\\Pr\b", re.I),
    "inequality": re.compile(r"\binequalit(?:y|ies)\b|\\(?:leq?|geq?|[lg]eqslant)\b", re.I),
}
FORMAL = re.compile(r"\b(?:Lean\s*4|Lean theorem prover|mathlib4?|Isabelle/HOL|Coq|Rocq)\b", re.I)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def statement_key(env, kind):
    """Strip local environment wrappers and labels for a conservative literal overlap check."""
    env = env.split(r"\begin{proof}", 1)[0]
    env = env.removeprefix(r"\begin{" + kind + "}")
    env = re.sub(r"^\s*\[[^\]]*\]", "", env)
    env = re.sub(r"\\(?:label|tag)\{[^{}]*\}", "", env)
    return digest(" ".join(env.split()))


def cohort(rows):
    manifest = json.loads((ROOT / "manuscripts.json").read_bytes())
    if manifest != dict(freeze=FREEZE_SHA256, ids=expanded(rows)):
        raise ValueError("Source pilot membership changed")
    return manifest["ids"]


class Evidence:
    def __init__(self):
        self.features = {}
        self.by_statement = defaultdict(set)
        self.by_repo = defaultdict(set)

    def observe(self, ident, texts, claims):
        source = "\n".join(texts.values())
        for repo in REPO.findall(source):
            self.by_repo[digest(repo.casefold().removesuffix(".git").strip("./"))].add(ident)
        signs = set()
        cited = 0
        for claim in claims:
            excerpt = arxiv.active(claim["excerpt"])
            kind = claim["kind"]
            env = excerpt.split(r"\end{" + kind + "}", 1)[0]
            self.by_statement[statement_key(env, kind)].add(ident)
            cited += bool(re.search(r"\\cite\w*\b", env))
            signs.update(k for k, rx in SIGNALS.items() if rx.search(excerpt))
        self.features[ident] = dict(signals=sorted(signs), cited=cited,
                                    mentions_formal=bool(FORMAL.search(source)))
        labels = Counter(c["id"] for c in claims)
        duplicates = sum(1 for count in labels.values() if count > 1)
        if duplicates:
            self.features[ident].update(duplicate_labels=duplicates, discarded=len(claims))

    def overlaps(self, rows):
        def cross(mapping):
            return {key: sorted(ids) for key, ids in mapping.items()
                    if len({rows[k]["split"] for k in ids}) > 1}
        return dict(statement=cross(self.by_statement), repository=cross(self.by_repo))


def summarize(report, rows, evidence):
    records, totals = [], Counter()
    for entry in report["records"]:
        ident = entry["paper"]
        source = rows[ident]
        claims = entry.get("claims", [])
        counts = Counter(c["kind"] for c in claims)
        metrics = dict(anchors=len(claims), edges=len(entry.get("candidate_dependencies", [])),
                       adjacent=sum(c["adjacent_proof"] for c in claims),
                       provisional=len(entry.get("source_mappings", {})))
        totals.update(metrics)
        totals.update(counts)
        totals.update(papers=1, fetched=int("archive_sha256" in entry), with_anchors=int(bool(claims)))
        summary = dict(id=ident, edition=entry["edition"], split=source["split"],
                       category=source["category"], inventory_sha256=digest(entry),
                       archive_sha256=entry.get("archive_sha256"), kinds=dict(counts),
                       chain=entry.get("longest_candidate_chain"), **metrics)
        for field in ("error", "raw_openings", "bold_headings", "recovery", "alternate_error"):
            if field in entry:
                summary[field] = entry[field]
        if ident in evidence.features:
            summary.update(evidence.features[ident])
        records.append(summary)
    return dict(freeze=FREEZE_SHA256, records=records, totals=dict(totals),
                overlap=evidence.overlaps(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--fetch", action="store_true", help="Download missing exact source archives")
    parser.add_argument("--verify", action="store_true", help="Compare to committed source and inventory digests")
    parser.add_argument("--anchors", type=Path, help="New file for full source anchors, without excerpts")
    args = parser.parse_args()
    rows = load()
    keys = cohort(rows)
    args.cache.mkdir(exist_ok=True, parents=True)
    evidence = Evidence()
    result = process(args.cache, rows, keys, args.fetch, observe=evidence.observe, recover=True)
    if args.anchors:
        with args.anchors.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
    report = summarize(result, rows, evidence)
    if args.verify:
        expected = json.loads((ROOT / "source-scan.json").read_bytes())
        if expected != report:
            parser.error("Source scan differs from archive. Re-run without --verify and inspect differences.")
        print(json.dumps(report["totals"], sort_keys=True))
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
        if report["totals"]["fetched"] != len(keys):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
