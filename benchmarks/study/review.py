"""Blinded human assessment and conservative, evidence-bound whole-paper scoring."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from run import digest, encode, jobs, read, store

VERDICTS = ("match", "mismatch", "unresolved")


def candidates(output):
    locked = read(output/"manifest.json")["locked"]
    for job in jobs(locked):
        if job["track"] not in ("translation", "paper"):
            continue
        key = digest(encode(job))
        cell = read(output/(key+".json"))
        if cell["job"] != key:
            raise ValueError("Mixed trial")
        yield job, cell


def items(output):
    for job, cell in candidates(output):
        case = job["case"]
        for c in case["claims"]:
            row = cell["result"].get("rows", {}).get(c["id"], {})
            # Bind the pair to the actual candidate file, including rejected
            # attempts. Withhold the reference, outcome, arm and paper ID.
            key = digest(encode([cell, c["id"]]))
            proposal = row.get("proposal", {})
            yield key, job, c, proposal, row.get("ok", False)


def packet(output, phase):
    entries = {}
    for key, job, c, proposal, _ in items(output):
        if not proposal.get("statement"):
            continue
        record = dict(manuscript=c["manuscript"], statement=proposal["statement"])
        if phase == "argument":
            if job["track"] != "paper" or not proposal.get("proof"):
                continue
            record.update(proof=proposal["proof"], dependencies=c.get("deps", []))
        entries[key] = record
    return dict(phase=phase, entries=entries)


def reconcile(forms, expected):
    """Require two named initial decisions. Disagreements need third-party adjudication."""
    expected_hash = digest(encode(expected))
    readers = set()
    for form in forms:
        reviewer = form["reviewer"].strip().casefold()
        if not reviewer or reviewer in readers or form["packet_sha256"] != expected_hash:
            raise ValueError("Duplicate reader or stale forms")
        readers.add(reviewer)
        if form["decisions"].keys() - expected["entries"].keys():
            raise ValueError("Unknown item")
        for decision in form["decisions"].values():
            if decision["verdict"] not in VERDICTS or not decision["evidence"].strip():
                raise ValueError("Missing judgment or evidence")
    if len(forms) not in (0, 2, 3):
        raise ValueError("Supply two independent reviews and an optional adjudication")

    resolved = {}
    for key in expected["entries"]:
        votes = [form["decisions"].get(key, {}).get("verdict") for form in forms]
        if not votes or None in votes[:2]:
            resolved[key] = "unresolved"
        elif votes[0] == votes[1]:
            resolved[key] = votes[0]
        else:
            resolved[key] = (votes[2] if len(votes) > 2 else None) or "unresolved"
    return resolved


def assess(output, statements=(), arguments=(), witnesses=None):
    state = reconcile(statements, packet(output, "statement"))
    proof = reconcile(arguments, packet(output, "argument"))
    witnesses = witnesses or {}
    # Only a custodian who has independently checked each receipt and the
    # inventory can attest to witnesses. The runner never makes that claim.
    counts, trials = defaultdict(lambda: defaultdict(int)), defaultdict(list)
    for key, job, c, proposal, ok in items(output):
        group = (job["track"], job["arm"]["id"])
        block = (*group, job["case"]["id"], job["repeat"])
        stat = counts[group]
        verdict = state.get(key, "unresolved")
        stat["assigned"] += 1
        stat["translated"] += bool(proposal.get("statement"))
        stat[verdict] += 1
        if job["track"] == "paper" and job["case"]["scope"] == "paper":
            witness = witnesses.get(key, {})
            witnessed = bool(witness.get("reviewer", "").strip() and witness.get("receipt_uri", "").strip()
                             and witness.get("confirmed") is True)
            trials[block].append(ok and verdict == "match" and proof.get(key) == "match" and witnessed)
    out = []
    for (track, arm), stat in counts.items():
        reviewed = stat["match"]+stat["mismatch"]
        complete = [all(v) for k,v in trials.items() if k[:2] == (track, arm)]
        out.append(dict(track=track, arm=arm, **stat,
                        statement_review_coverage=reviewed/stat["assigned"],
                        matched_among_reviewed=stat["match"]/reviewed if reviewed else None,
                        confirmed_per_assigned=stat["match"]/stat["assigned"],
                        paper_trials=len(complete),
                        complete_paper_trials=sum(complete) if complete else None))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    export = sub.add_parser("packet")
    export.add_argument("phase", choices=["statement", "argument"])
    export.add_argument("target", type=Path)
    summary = sub.add_parser("score")
    for phase in ("statements", "arguments"):
        summary.add_argument("--"+phase, type=Path, nargs="+", default=[])
    summary.add_argument("--witnesses", type=Path)
    args = parser.parse_args()
    if args.action == "packet":
        store(args.target, packet(args.output, args.phase))
    else:
        def forms(paths):
            return [json.loads(p.read_bytes()) for p in paths]
        witnesses = json.loads(args.witnesses.read_bytes()) if args.witnesses else {}
        print(json.dumps(assess(args.output, forms(args.statements), forms(args.arguments), witnesses), indent=2))


if __name__ == "__main__":
    main()
