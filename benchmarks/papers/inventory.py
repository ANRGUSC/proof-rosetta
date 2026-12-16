"""Inventory public paper sources without committing manuscripts, proof scripts or answers."""
import argparse
from functools import partial
from graphlib import TopologicalSorter, CycleError
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys
import tarfile
import time
from urllib.error import HTTPError, URLError

from . import load, FREEZE_SHA256, ROOT
from .build import CATEGORIES

sys.path.insert(0, str(ROOT.parents[1] / "build-proof-atlas/scripts"))
import import_arxiv as arxiv


def sample(rows):
    """First dev edition by numeric arXiv ID for each primary category."""
    first = {}
    for k, row in sorted(rows.items()):
        if row["split"] == "dev" and row.get("evidence") == "abstract":
            first.setdefault(row["category"], k)
    return [first[cat] for cat in CATEGORIES if cat in first]


def expanded(rows):
    """Round-robin the pilot plus up to nine new families per primary field."""
    first = sample(rows)
    seen = {rows[k]["family"] for k in first}
    ordered = sorted(rows, key=lambda k: sha256(("expansion-v1:" + k).encode()).hexdigest())
    baskets = []
    for cat in CATEGORIES:
        chosen = []
        for ident in ordered:
            record = rows[ident]
            if (record.get("category") == cat and record.get("evidence") == "abstract"
                    and record["family"] not in seen):
                chosen.append(ident)
                seen.add(record["family"])
                if len(chosen) == 9:
                    break
        baskets.append(chosen)
    return first + [b[i] for i in range(9) for b in baskets if i < len(b)]


def inventory(data, *, observe=None, main=None, auxiliary=None):
    """Draft claim anchors. All auto-assigned IDs require independent review."""
    files = arxiv.source_files(data)
    if auxiliary:
        alias, content = auxiliary
        if alias.casefold() in {name.casefold() for name in files}:
            raise ValueError("Ambiguous TeX alias")
        files[alias] = content
    order, texts, _ = arxiv.ordered_sources(files, main)
    names = {k: k.title() for k in arxiv.KINDS}
    kinds = {k: k for k in arxiv.KINDS}
    for name in order:
        for env, printed, canonical in arxiv.parse_newtheorems(texts[name]):
            names[env] = printed
            kinds[env] = canonical
    claims, assigned, matched = [], {}, set()
    openings = re.compile(r"\\begin\{(?:" + "|".join(map(re.escape, sorted(names))) + r")\}")
    for index, name in enumerate(order):
        text = files[name].decode("utf-8-sig")
        path = "manuscript/tex/" + name
        for line, content in enumerate(texts[name].split("\n"), 1):
            if openings.search(content):
                assigned[f"{path}:{line}"] = f"draft-{index}-{line}"
        claims.extend(arxiv.inventory(text, path, sorted(names), source_mappings=assigned,
                                       matched_mappings=matched))
    if observe is not None:
        observe(texts, claims)
    if len(set(c["id"] for c in claims)) != len(claims):
        raise ValueError("Duplicate candidate claim anchors")
    if not claims:
        raise ValueError("No theorem environments recognized")
    _, edges = arxiv.identify(claims, [], names)
    anchors = []
    for claim in claims:
        kind = claim["kind"]
        # Never emit claim text. Hash only through the end of the environment,
        # excluding adjacent proof text. Nested proofs are a manual-review flag.
        end = r"\end{" + kind + "}"
        env = arxiv.active(claim["excerpt"]).split(end, 1)[0] + end
        anchors.append(dict(id=claim["id"], kind=kinds[kind], file=claim["file"],
                            line=claim["line"], adjacent_proof=claim["adjacent_proof"],
                            nested_proof=r"\begin{proof}" in env,
                            environment_sha256=sha256(env.encode()).hexdigest()))
    graph = {c["id"]: set() for c in claims}
    for edge in edges:
        graph[edge["claim"]].add(edge["prerequisite"])
    depth = {}
    try:
        for label in TopologicalSorter(graph).static_order():
            depth[label] = 1 + max((depth[p] for p in graph[label]), default=0)
        longest_chain = max(depth.values())
    except CycleError:
        longest_chain = None
    return dict(claims=anchors, candidate_dependencies=edges, unused_tex=len(files)-len(order),
                longest_candidate_chain=longest_chain,
                source_mappings={k: assigned[k] for k in sorted(matched)})


def inspect_source(data, observe=None):
    """Preserve strict failures, then try the importer's explicit-main option.

    A class declaration can live in preamble.tex rather than the root document.
    Never silently invent a source order or ignore missing inputs.
    """
    if data.startswith(b"%PDF-"):
        return dict(error="PDF-only submission")
    try:
        return inventory(data, observe=observe)
    except ValueError as error:
        failure = str(error)
    report = dict(error=failure)
    try:
        texts = {k: arxiv.active(v.decode("utf-8-sig"))
                 for k, v in arxiv.source_files(data).items()}
    except ValueError:
        return report
    # The importer appends ".tex" even when \\input names a bibliography or
    # diagram style file. Resolve exactly one regular, bounded root member.
    # Never extract files or skip an unresolved input.
    match = re.fullmatch(r"Repeated or unavailable TeX input: ([\w-]+\.(?:bbl|tikzstyles))\.tex", failure)
    if match:
        name = match[1]
        try:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
                members = [m for m in archive if m.name.removeprefix("./") == name]
                if len(members) != 1 or not members[0].isfile() or members[0].size > 1024**2:
                    return report
                aux = archive.extractfile(members[0]).read()
            # The auxiliary is never itself a source of claims.
            found = inventory(data, observe=observe, auxiliary=(name + ".tex", aux))
            if any(c["file"].endswith("/" + name + ".tex") for c in found["claims"]):
                return report
            return dict(found, recovery=dict(auxiliary=name, sha256=sha256(aux).hexdigest(),
                                             first_error=failure))
        except (ValueError, tarfile.TarError) as error:
            report["alternate_error"] = str(error)
    roots = [name for name, text in texts.items() if r"\begin{document}" in text]
    classes = [name for name, text in texts.items() if re.search(r"\\documentclass\b", text)]
    if len(roots) == 1 and classes != roots:
        try:
            return dict(inventory(data, observe=observe, main=roots[0]),
                        recovery=dict(main=roots[0], first_error=failure))
        except ValueError as error:
            report["alternate_error"] = str(error)
    # Diagnostic only. Unvisited files can contain older drafts.
    markers = re.compile(r"\\begin\{(?:theorem|thm|lemma|lem|proposition|prop|corollary|cor)\*?\}", re.I)
    report["raw_openings"] = sum(len(markers.findall(text)) for text in texts.values())
    headings = re.compile(r"(?:\{\s*\\bf\s+|\\textbf\s*\{\s*)"
                          r"(?:theorem|lemma|proposition|corollary)\s+\d+(?:\.\d+)*\.?\s*\}", re.I)
    report["bold_headings"] = sum(len(headings.findall(text)) for text in texts.values())
    return report


def process(cache, rows, keys, fetch, *, observe=None, recover=False):
    result = []
    for ident in keys:
        row = rows[ident]
        version = row["edition"]
        if not re.fullmatch(r"\d{4}\.\d{5}v\d+", version):
            raise ValueError("Use pinned Git manuscript for this project")
        entry = dict(paper=ident, edition=version, category=row.get("category"))
        file = cache / version
        try:
            if fetch and not file.exists():
                try:
                    data = arxiv.fetch("https://export.arxiv.org/src/" + version)
                finally:
                    time.sleep(3.1)
                with file.open("xb") as f:
                    f.write(data)
            with file.open("rb") as f:
                data = arxiv.read_bounded(f)
            entry["archive_sha256"] = sha256(data).hexdigest()
            callback = partial(observe, ident) if observe is not None else None
            scan = inspect_source if recover else inventory
            entry.update(scan(data, observe=callback))
        except HTTPError as error:
            if error.code in (403, 429):
                raise
            entry["error"] = "Missing source archive" if error.code == 404 else str(error)
        except FileNotFoundError:
            entry["error"] = "Missing source archive"
        except (ValueError, OSError, URLError) as error:
            entry["error"] = str(error)
        result.append(entry)
    return dict(freeze=FREEZE_SHA256, records=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--sample", action="store_true")
    target.add_argument("--paper", action="append", help="Training or development paper ID")
    parser.add_argument("--fetch", action="store_true", help="Download missing arXiv submissions")
    parser.add_argument("--verify", action="store_true", help="Compare --sample to the archived result")
    args = parser.parse_args()
    if args.verify and not args.sample:
        parser.error("--verify requires --sample")
    rows = load()
    if args.paper and not set(args.paper) <= rows.keys():
        parser.error("Unknown or embargoed paper ID")
    args.cache.mkdir(parents=True, exist_ok=True)
    report = process(args.cache, rows, sample(rows) if args.sample else args.paper, args.fetch)
    if args.verify:
        expected = json.loads((ROOT / "development-inventory.json").read_bytes())
        if expected != report:
            parser.error("Sample changed. Compare the unverified JSON to the archive.")
        n = sum(len(r.get("claims", [])) for r in report["records"])
        errors = sum("error" in r for r in report["records"])
        print(f"Reproduced {n} candidate anchors and {errors} recorded import failure(s)")
        return
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if any("error" in r for r in report["records"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
