"""Screen exports before any learned features or popularity counts are computed."""
from collections import defaultdict, deque
from hashlib import sha256
import json

from . import validate_sources


def type_digest(tokens):
    """SHA-256 over Semantic.lean's prefix encoding, with binder names removed."""
    if not tokens or not isinstance(tokens, (list, tuple)) or not all(isinstance(x, str) for x in tokens):
        raise ValueError("Missing elaborated type")
    return sha256(json.dumps(tokens, separators=(",", ":")).encode()).hexdigest()


def clean_rows(rows, target, origins, blocked_types, *, blocked_names=(), trusted_names=()):
    """Filter an export to a dependency-closed subset modulo declared library primitives.

    origins maps exact training module names to lists of contributing paper IDs.
    trusted_names are exact declarations in an independently audited, frozen
    toolchain/library. A declaration in the export cannot use that exception.
    Unknown references cause exclusion, including references to omitted helpers.
    """
    forbidden = {type_digest(t) for t in blocked_types}
    if not forbidden:
        raise ValueError("No target type supplied")
    all_sources = set()
    for module, sources in origins.items():
        if not module or not isinstance(sources, list) or not sources:
            raise ValueError("Every training module needs paper provenance")
        all_sources.update(sources)
    validate_sources(target, list(all_sources))
    catalog, excluded, users = {}, set(blocked_names), defaultdict(list)
    for row in rows:
        name, module, _, _, tokens, refs, deps, _ = row
        if name in catalog:
            raise ValueError("Duplicate declaration")
        catalog[name] = row
        if module not in origins or type_digest(tokens) in forbidden:
            excluded.add(name)
        references = set(refs) | set(deps)
        for t in tokens:
            if t.startswith(":"):
                references.add(t[1:])
            elif t.startswith("."):
                references.add(t[1:].rsplit(".", 1)[0])
        for ref in references:
            users[ref].append(name)
    excluded.update(users.keys() - catalog.keys() - set(trusted_names))
    queue = deque(excluded)
    while queue:
        for name in users.get(queue.popleft(), ()):
            if name not in excluded:
                excluded.add(name)
                queue.append(name)
    return [r for n, r in catalog.items() if n not in excluded], sorted(catalog.keys() & excluded)


def build_index(export, path, policy):
    """Create a fresh SQLite index and study artifact descriptor in a curation area."""
    import sys
    from pathlib import Path

    from . import FREEZE_SHA256, ROOT, checked_artifact
    sys.path.insert(0, str(ROOT.parents[1] / "build-proof-atlas/scripts"))
    from semantic import create, read_export

    targets, origins = policy["targets"], policy["origins"]
    if not isinstance(targets, list) or not targets or not isinstance(origins, dict):
        raise ValueError("Supply a target list and training-module provenance")
    sources = sorted({k for members in origins.values() for k in members})
    for target in targets:
        validate_sources(target, sources)
    rows, _ = clean_rows(read_export(export), targets[0], origins, policy["blocked_types"],
                         blocked_names=policy.get("blocked_names", ()),
                         trusted_names=policy.get("trusted_names", ()))
    path = Path(path).resolve()
    create(path, rows, dict(corpus=FREEZE_SHA256))
    record = dict(freeze=FREEZE_SHA256, kind="index", papers=sources,
                  sha256=sha256(path.read_bytes()).hexdigest(),
                  types=sorted({type_digest(r[4]) for r in rows}))
    forbidden = [type_digest(t) for t in policy["blocked_types"]]
    checked_artifact(targets[0], forbidden, path, record)
    return dict(path=str(path), sources=sources, provenance=record)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("export", type=Path, help="Unmodified output of semantic.export")
    p.add_argument("policy", type=Path, help="Custodian-provided JSON exclusions and provenance")
    p.add_argument("database", type=Path, help="Fresh SQLite index path")
    args = p.parse_args()
    print(json.dumps(build_index(args.export, args.database, json.loads(args.policy.read_bytes()))))
