"""Export selected review packets without changing the atlas or running Lean."""
import hashlib
import json

import author_review


def _counts(report, key, fields):
    counts = report.get(key)
    if not isinstance(counts, dict) or any(
        type(counts.get(field)) is not int or not 0 <= counts[field] < 2**53 for field in fields
    ) or sum(counts[field] for field in fields[1:]) > counts["total"]:
        raise ValueError(f"Invalid {key} counts in holdout report")
    return {field: counts[field] for field in fields}


def _claim(packet, report):
    label = packet["id"]
    view = packet["view"]
    bindings = view["bindings"]
    declaration = bindings["expected"]
    snippets = packet["sources"]
    if (not packet["statement_checked"] or not declaration or not snippets
            or snippets[0]["name"] != declaration or any(not s["text"].strip() for s in snippets)):
        raise ValueError(f"{label}: refresh the statement audit and source locations before exporting")
    statement = "\n\n".join(s["text"] for s in snippets)
    location = packet["paper_source"]
    evidence = []

    def add(kind, status, detail):
        evidence.append(dict(kind=kind, status=status, detail=detail))

    if packet["refutation"]:
        add("proof", "fail", "Checked negation of this formal statement")
    elif packet["conditional"]:
        add("proof", "unknown", "Conditional proof with outstanding assumptions")
    elif packet["checked"]:
        add("proof", "pass", "Local proof receipt for " + packet["proof_declaration"])
    else:
        add("proof", "unknown", "Statement check only")

    status = "unknown"
    if packet["disputed"] or packet["needs_author_confirmation"] or packet["refutation"]:
        if view.get("result") == "difference":
            status = "fail"
    elif packet["approved"]:
        status = "pass"
    detail = "Author approved this statement" if status == "pass" else packet["issue"] or packet["assessment"]
    add("statement_review", status, detail)
    if packet["witness"]:
        add("witness", "pass", "Hypothesis witness recorded for " + packet["witness"]["declaration"])

    claim = dict(id=label, source=f"{view['edition']} ({location['file']}:{location['line']})",
                 declaration=declaration, statement=statement,
                 statement_sha256=hashlib.sha256(statement.encode("utf-8")).hexdigest(),
                 evidence=evidence)
    if report is not None:
        if report.get("bindings") != bindings:
            raise ValueError(f"{label}: stale holdout report, rerun against the current review inputs")
        tests = _counts(report, "holdouts", ("total", "passed"))
        mutations = _counts(report, "mutations", ("total", "detected", "invalid"))
        if not tests["total"] or (tests["passed"] != tests["total"] and mutations["total"]):
            raise ValueError(f"{label}: require baseline tests and a passing baseline before mutation")
        claim.update(holdouts=tests, mutations=mutations)
    return claim


def export(root, labels, reports=()):
    if not labels or len(labels) != len(set(labels)) or any(not name.strip() for name in labels):
        raise ValueError("Choose one or more distinct claim labels to export")
    by_id = {}
    for path in reports:
        report = json.loads(path.read_bytes())
        if not isinstance(report, dict) or report.get("schema") != "proof-rosetta.holdouts.v1":
            raise ValueError(f"{path}: expected a Proof Rosetta v1 holdout report")
        label = report.get("id")
        if label not in labels or label in by_id:
            raise ValueError(f"{path}: supply at most one report per selected claim")
        by_id[label] = report
    claims = [_claim(author_review.get_packet(root, label), by_id.get(label)) for label in labels]
    return dict(schema="semantic-evidence.v1", producer="proof-rosetta", claims=claims)
