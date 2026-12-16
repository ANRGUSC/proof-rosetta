"""Offline split checker. Run from the repository root with python -m benchmarks.papers."""
import argparse
from collections import Counter
import json
from . import FREEZE_SHA256, _snapshot, load, validate_sources

parser = argparse.ArgumentParser(description=__doc__)
actions = parser.add_mutually_exclusive_group()
actions.add_argument("--split", choices=["train", "dev"], help="Print paper records as JSONL")
actions.add_argument("--paper", help="Show one public record and check source provenance")
parser.add_argument("--source", action="append", default=[], help="A training source ID")
args = parser.parse_args()
rows = load()
if args.source and not args.paper:
    parser.error("--source requires --paper")
if args.paper:
    validate_sources(args.paper, args.source)
    print(json.dumps(rows[args.paper], ensure_ascii=False))
elif args.split:
    for ident, row in rows.items():
        if row["split"] == args.split:
            print(json.dumps(dict(id=ident, **row), ensure_ascii=False))
else:
    info, _ = _snapshot()
    print(json.dumps(dict(freeze=FREEZE_SHA256, counts=info["counts"], families=info["families"],
                          fields=dict(Counter(x.get("category", "development pair")
                                              for x in rows.values()))), indent=2))
