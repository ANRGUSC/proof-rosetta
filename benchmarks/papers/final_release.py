"""For a separate final evaluation custodian only. No network or paper body access."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from . import _checked, _snapshot, FREEZE_SHA256


def resolve(screening_data, commitments):
    result = {}
    for row in screening_data["sampled_records"]:
        edition = row["arxiv_id"] + "v1"
        key = sha256(edition.encode()).hexdigest()
        if key in commitments:
            result[key] = dict(edition=edition, url="https://arxiv.org/abs/" + edition,
                               family=commitments[key], split="held_out")
    if set(result) != set(commitments):
        raise ValueError("Could not reconstruct all reserve commitments")
    return [result[k] for k in sorted(result)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--open-final", required=True, choices=[FREEZE_SHA256],
                   help="Explicitly supply the protocol hash to unseal the list")
    p.add_argument("screening_file", type=Path, help="Pinned upstream lean_eligibility_t2.json")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    info, files = _snapshot()
    data = json.loads(_checked(args.screening_file, info["upstream_e2_sha256"]))
    rows = resolve(data, json.loads(files["reserve.json"]))
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(dict(freeze=FREEZE_SHA256, rows=rows), out, indent=2)


if __name__ == "__main__":
    main()
