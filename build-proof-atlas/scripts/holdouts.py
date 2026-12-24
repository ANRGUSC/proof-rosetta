"""Optional paper-only test commitment and Lean-checked arithmetic mutation runs."""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

import atlas
import author_review as review
from correspondence import kernel, workflow
from correspondence.compare import evaluate
from correspondence.language import parse, render

SCHEMA = "proof-rosetta.holdouts.v1"
LIMIT = 32


def paper(root, cid):
    project = json.loads((root / "project.json").read_bytes())
    claims = atlas.manuscript_claims(root, project)
    claim = next((c for c in claims if c["id"] == cid), None)
    if not claim:
        raise ValueError("unknown manuscript claim")
    # No work entries, translations, reviews, Lean code or receipt metadata.
    packet = dict(id=cid, file=claim["file"], line=claim["line"], excerpt=claim["excerpt"],
                  manuscript={s["path"]: atlas.read_source(root, s).decode("utf-8-sig")
                              for s in project["tex"]})
    return packet, project, claim


def validate(tests):
    if not isinstance(tests, dict) or set(tests) != {"prefix", "cases"}:
        raise ValueError("tests require prefix and cases")
    prefix, cases = tests["prefix"], tests["cases"]
    if (not isinstance(prefix, list) or len(prefix) > 16
            or any(not isinstance(b, str) or not re.fullmatch("([∀∃]) (Nat|Int)", b)
                   for b in prefix) or len({b[2:] for b in prefix}) > 1):
        raise ValueError("use a uniform list of up to 16 binders such as [\"∀ Nat\", \"∃ Nat\"]")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 64:
        raise ValueError("supply 1 to 64 independent cases")
    seen = set()
    for i, case in enumerate(cases, 1):
        if (not isinstance(case, dict) or set(case) != {"args", "guard", "output", "why"}
                or type(case["guard"]) is not bool or type(case["output"]) is not bool
                or not isinstance(case["why"], str) or not case["why"].strip()):
            raise ValueError(f"case {i} needs args, boolean guard and output, and a source rationale")
        args = case["args"]
        if (not isinstance(args, list) or len(args) != len(prefix)
                or any(type(n) is not int or abs(n) >= 10**24 or (n < 0 and b.endswith("Nat"))
                       for n, b in zip(args, prefix)) or tuple(args) in seen):
            raise ValueError(f"case {i} has invalid, missing or repeated arguments")
        seen.add(tuple(args))


def commitment(packet, secret):
    validate(secret["tests"])
    if not re.fullmatch("[0-9a-f]{64}", secret["salt"]):
        raise ValueError("invalid seal")
    return dict(schema=SCHEMA, id=packet["id"], paper=review.digest(packet),
                commitment=review.digest(dict(packet=packet, secret=secret)))


def freeze(root, seal):
    cid = seal["id"]
    packet, project, claim = paper(root, cid)
    if (seal.get("schema") != SCHEMA or seal.get("paper") != review.digest(packet)
            or not re.fullmatch("[0-9a-f]{64}", seal["commitment"])):
        raise ValueError("invalid commitment or changed manuscript")
    work = project.get("work", {}).get(cid, {})
    audit, _ = atlas.current_statement_audit(root, cid, work)
    package = atlas.local(root, review._audit_package(work))
    sources = review.exact_sources(root, work, audit)
    target = next((s for s in sources if s["name"] == audit["expected"]), None)
    if (not target or target["file"] not in audit["checked_inputs"]
            or not target["file"].endswith(".lean") or not audit["statement"]["sha256"]
            or not kernel.IDENT.fullmatch(audit["expected"])
            or (package / "lean-toolchain").read_text(encoding="utf-8-sig").strip() != audit["toolchain"]):
        raise ValueError("need an audited statement module and matching Lean toolchain")
    candidate = parse(workflow.read_candidate(sources, audit))
    frozen = dict(seal=seal, bindings=review.bindings(project, claim, audit),
                  audit=review.digest(audit), candidate=review.digest(candidate.lean()))
    return frozen, packet, candidate, package, target["file"][:-5].replace("/", ".")


def edits(term):
    """Single-site edits in stable preorder, with no access to private test inputs."""
    op, *args = term
    opposite = {"≤": "<", "<": "≤", ">": "≥", "≥": ">", "=": "≠", "≠": "="}
    if op in opposite:
        yield "change comparison", (opposite[op], *args)
    if op == "∧":
        # An exposed implication would be read back as a new premise.
        if args[0][0] != "→":
            yield "drop right conjunct", args[0]
        if args[1][0] != "→":
            yield "drop left conjunct", args[1]
    if op == "num" and args[0] < 10**24 - 1:
        yield "increment constant", ("num", args[0] + 1)
    for i, child in enumerate(args):
        if op == "^" and i == 1 and child == ("num", 128):
            continue
        if isinstance(child, tuple):
            for label, new in edits(child):
                yield label, (op, *args[:i], new, *args[i+1:])


def mutants(c):
    for i, (q, domain) in enumerate(c.prefix):
        changed = ("∃" if q == "∀" else "∀", domain)
        yield f"flip binder {i+1}", replace(c, prefix=c.prefix[:i] + (changed,) + c.prefix[i+1:])
    for i, guard in enumerate(c.guards):
        before, after = c.guards[:i], c.guards[i+1:]
        yield f"drop premise {i+1}", replace(c, guards=before + after)
        for label, edited in edits(guard):
            yield f"premise {i+1}, {label}", replace(c, guards=before + (edited,) + after)
    for label, edited in edits(c.output):
        yield f"output, {label}", replace(c, output=edited)


def probe(index, c, tests, expected=None):
    # Positional variables only. The independent writer controls integers and
    # expectations, never code. Lean verifies *observations*, even on a mismatch.
    name = f"HeldOut{index}"
    prefix = [f"{q} {d}" for q, d in c.prefix]
    lines = [f"namespace {name}", f"def candidate : Prop := {c.lean()}"]
    checks, failures = [], []

    def prove(label, proposition, proof):
        lines.extend([f"theorem {label} : {proposition} := {proof}", f"#print axioms {label}"])
        checks.append(f"{name}.{label}")

    if expected:
        prove("binding", f"_root_.{expected} = candidate", "rfl")
    if prefix != tests["prefix"]:
        failures.append(dict(field="prefix", actual=prefix, expected=tests["prefix"]))
    else:
        for i, case in enumerate(tests["cases"], 1):
            args = case["args"]
            values = [f"({x} : {c.domain})" for x in args]
            observed = []
            for field, term in [("guard", c.guard), ("output", c.output)]:
                actual = evaluate(term, args, c.domain)
                expr = render(term, values, domain=c.domain)
                observed.append(f"({expr})" if actual else f"(¬ ({expr}))")
                if actual != case[field]:
                    failures.append(dict(case=i, field=field, actual=actual, expected=case[field]))
            prove(f"row{i}", " ∧ ".join(observed), "by decide")
    lines.append(f"end {name}")
    return "\n".join(lines) + "\n", checks, failures


def run(root, frozen, secret):
    current, packet, c, package, module = freeze(root, frozen["seal"])
    if current != frozen:
        raise ValueError("target changed after freeze")
    if commitment(packet, secret) != frozen["seal"]:
        raise ValueError("tests do not match the original commitment")
    tests = secret["tests"]
    header = kernel.header([module])
    program, checks, failures = probe(0, c, tests, current["bindings"]["expected"])
    baseline = kernel.replay(header + program, checks, package)
    total = len(tests["cases"])
    failed = total if any(f["field"] == "prefix" for f in failures) else len({f["case"] for f in failures})
    results, pending = [], []
    seen = {c.lean()}
    truncated = False
    if not failures:
        for label, mutant in mutants(c):
            statement = mutant.lean()
            if statement in seen:
                continue
            if len(results) >= LIMIT:
                truncated = True
                break
            seen.add(statement)
            item = dict(edit=label, statement=statement)
            results.append(item)
            try:
                text, names, differences = probe(len(results), mutant, tests)
                pending.append((item, text, names, differences))
            except ValueError as exc:
                item.update(status="invalid", error=str(exc))

    def replay(batch):
        try:
            receipt = kernel.replay(header + "".join(b[1] for b in batch),
                                    [n for b in batch for n in b[2]], package)
        except kernel.Rejection as exc:
            # Isolate elaboration failures. Never turn them into detections.
            if len(batch) > 1:
                mid = len(batch) // 2
                replay(batch[:mid])
                replay(batch[mid:])
            else:
                batch[0][0].update(status="invalid", error=str(exc)[:300])
            return
        for item, _, _, differences in batch:
            item.update(status="detected" if differences else "survived", replay=receipt["sha256"])
            if differences:
                item["first_difference"] = differences[0]

    if pending:
        replay(pending)
    if freeze(root, frozen["seal"])[0] != frozen:
        raise ValueError("target changed during replay")
    return dict(schema=SCHEMA, id=packet["id"], bindings=current["bindings"],
                commitment=frozen["seal"]["commitment"], freeze_sha256=review.digest(frozen),
                holdouts=dict(total=total, passed=total-failed), failures=failures,
                baseline_replay=baseline["sha256"],
                mutations=dict(total=len(results), detected=sum(m["status"] == "detected" for m in results),
                               invalid=sum(m["status"] == "invalid" for m in results)),
                truncated=truncated, results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, fields, help_text in [
        ("packet", "project claim", "print only the paper for the test writer"),
        ("seal", "packet tests private", "create a new private suite and print its public commitment"),
        ("freeze", "project commitment", "bind the commitment to the current audited target"),
        ("run", "project frozen private", "check the frozen target and its mutants with installed Lean"),
    ]:
        sub = commands.add_parser(command, help=help_text)
        for field in fields.split():
            sub.add_argument(field, type=str if field == "claim" else Path)
    args = parser.parse_args()

    def read(path):
        return json.loads(path.read_bytes())

    if args.command == "packet":
        result = paper(args.project.resolve(), args.claim)[0]
    elif args.command == "seal":
        secret = dict(salt=secrets.token_hex(32), tests=read(args.tests))
        result = commitment(read(args.packet), secret)
        with os.fdopen(os.open(args.private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(secret, f)
    elif args.command == "freeze":
        result = freeze(args.project.resolve(), read(args.commitment))[0]
    else:
        result = run(args.project.resolve(), read(args.frozen), read(args.private))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(args.command == "run" and bool(result["failures"] or result["mutations"]["invalid"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f"holdouts: {exc}")
