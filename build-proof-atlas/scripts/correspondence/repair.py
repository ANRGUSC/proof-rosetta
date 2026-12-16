"""Repair only against a fixed independently grounded source. Never search for an easier theorem."""
from dataclasses import replace
from .compare import compare
from .language import from_english


def converge(source, candidate, validate=None, *, smt=False):
    """Monotone clause repair. Validate a fresh parse at every step and retain failed attempts."""
    visited, history = set(), []
    original = candidate
    while True:
        key = candidate.lean()
        if key in visited:
            return None, history + [dict(reason="repeated candidate", statement=key)]
        visited.add(key)
        d = compare(source, candidate, smt=smt)
        history.append(dict(statement=key, status=d["status"], diagnostics=d["diagnostics"],
                            counterexamples=d["counterexamples"]))
        if d["status"] in ("identical", "normalized"):
            if d["status"] == "normalized" and candidate != original:
                # After an actual discrepancy, restore the exact surface operation order too.
                candidate = source
                continue
            if validate is None or validate(candidate):
                return candidate, history
            history[-1]["reason"] = "independent replay failed"
            if candidate == source:
                return None, history
            candidate = source
        elif d["status"] == "unresolved" and original == candidate:
            history[-1]["reason"] = "no established discrepancy"
            return None, history
        elif candidate.prefix != source.prefix:
            # Scope changes can capture names or change arithmetic. Recompile the entire telescope.
            candidate = source
        elif candidate.guards != source.guards:
            candidate = replace(candidate, guards=source.guards)
        else:
            candidate = replace(candidate, output=source.output)
        candidate = from_english(candidate.english())
