"""Submission-date sensitivity analysis, without opening any reserved records."""
import argparse
from collections import Counter
from datetime import date
import json

from . import _snapshot, load


def sensitivity(cutoff):
    """Bounds on a publication-date filter. This cannot estimate training overlap."""
    info, _ = _snapshot()
    by_split = {"train": Counter(), "dev": Counter()}
    for row in load().values():
        if "published" not in row:
            status = "date_missing"
        elif date.fromisoformat(row["published"]) > cutoff:
            status = "after"
        else:
            status = "on_or_before"
        by_split[row["split"]][status] += 1
    # Only the release window is public. Avoid resolving reserve IDs or inferring
    # exact dates inside the window during model selection.
    count = info["counts"]["held_out"]
    return dict(hypothetical_cutoff=cutoff.isoformat(), public=by_split,
                reserved_after_min=count if cutoff < date(2026, 11, 1) else 0,
                reserved_after_max=count if cutoff < date(2026, 11, 30) else 0)


def classify(record):
    """Custodian-supplied judgments and dated evidence, evaluated outside the solver."""
    if record.get("known_overlap") is True:
        return "exclude"
    if record.get("known_overlap") is not False or not record.get("independent_review"):
        return "uncertain"
    if record.get("private") is True:
        return "prospective_private" if record.get("prior_commitment") and record.get(
            "no_prior_disclosure_attestation") else "uncertain"
    if not all(record.get(x) for x in ("model_id", "cutoff_evidence", "cutoff",
                                       "earliest_circulation", "circulation_evidence")):
        return "uncertain"
    cutoff = date.fromisoformat(record["cutoff"])
    earliest = date.fromisoformat(record["earliest_circulation"])
    return "post_cutoff_candidate" if earliest > cutoff else "possibly_seen"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dates", nargs="+", type=date.fromisoformat, help="Hypothetical UTC dates")
    for d in parser.parse_args().dates:
        print(json.dumps(sensitivity(d), sort_keys=True))
