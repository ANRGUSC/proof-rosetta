"""Schedule Gate 1 obligations and return draft proofs plus an independent assembly check."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import graphlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading

import atlas
from correspondence import workflow
from alignment import risks, parse_reading, verbalize
from audit_lean import axiom_report
from check_lean import select_lake
from draft_lean import Session, snapshot
from premises import shape, Index
from proof_search import digest, search, sweep


def schedule(graph):
    """Produce independent waves, longest remaining path first within each wave."""
    missing = set().union(*graph.values()) - graph.keys()
    if missing:
        raise ValueError(f"Missing prerequisites {sorted(missing)}")
    sorter = graphlib.TopologicalSorter(graph)
    sorter.prepare()
    layers, lengths = [], dict.fromkeys(graph, 1)
    while sorter.is_active():
        wave = sorter.get_ready()
        layers.append(wave)
        sorter.done(*wave)
    for wave in reversed(layers):
        for name in wave:
            for dep in graph[name]:
                lengths[dep] = max(lengths[dep], lengths[name]+1)
    return [sorted(layer, key=lambda k: (-lengths[k], k)) for layer in layers], lengths


def plan(root, claims=()):
    project = json.loads((root/"project.json").read_bytes())
    inventory = {c["id"]: c for c in atlas.manuscript_claims(root, project)}
    reader = json.loads(atlas.local(root, project["reader"]).read_bytes()) if project.get("reader") else {}
    graph = {cid: set() for cid in inventory}
    for edge in reader.get("dependencies", []):
        graph[edge["claim"]].add(edge["prerequisite"])
    layers, lengths = schedule(graph)
    scope = project.get("proof_work") or {}
    wanted = set(claims or inventory)
    if scope.get("mode") == "claim":
        allowed = {scope["claim"]}
        for wave in reversed(layers):
            for cid in wave:
                if cid in allowed:
                    allowed.update(graph[cid])
        wanted &= allowed
    if scope.get("paused"):
        wanted.clear()
    if wanted - graph.keys():
        raise ValueError("Unknown claim ID")
    work = project.get("work", {})
    tasks, blocked, groups = {}, {}, defaultdict(list)
    assessments = {}
    for wave in layers:
        for cid in wave:
            w = work.get(cid, {})
            status = w.get("status", "open")
            if status == "closed":
                closed = atlas.current_audit(root, cid, w)
                evidence = workflow.assess(root, project, inventory[cid], w, closed)
                assessments[cid] = evidence
                if (workflow.disputed(evidence) or graph[cid] & blocked.keys()):
                    blocked[cid] = "disputed correspondence or prerequisite"
                continue
            if cid not in wanted or status in ("refuted", "conditional", "blocked") or w.get("refutation"):
                blocked[cid] = "outside selection or unavailable"
                continue
            if graph[cid] & blocked.keys():
                blocked[cid] = "missing or disputed prerequisite"
                continue
            gate = w.get("statement_check")
            if not gate or w.get("assumes") or w.get("closure") or inventory[cid]["kind"] == "conjecture":
                blocked[cid] = "requires unconditional Gate 1 or separate review"
                continue
            receipt, _ = atlas.current_statement_audit(root, cid, w)
            evidence = workflow.assess(root, project, inventory[cid], w, receipt)
            assessments[cid] = evidence
            if workflow.disputed(evidence):
                blocked[cid] = "correspondence discrepancy"
                continue
            expected = receipt["expected"]
            if not re.fullmatch(r"[\w'.]+", expected):
                raise ValueError(f"Unsupported target {expected}")
            stmt = receipt["statement"]
            record = next(c for c in stmt["constants"] if c["name"] == expected)
            package = atlas.local(root, gate["package"])
            if (package/"lean-toolchain").read_text(encoding="utf-8-sig").strip() != receipt["toolchain"]:
                raise ValueError(f"{cid}: stale toolchain")
            source = record["file"]
            if source not in receipt["checked_inputs"] or not source.endswith(".lean"):
                raise ValueError(f"{cid}: missing checked statement module")
            module = source[:-5].replace("/", ".")
            if not re.fullmatch(r"[\w'.]+", module):
                raise ValueError(f"{cid}: unsupported statement module")
            hint = record.get("pp_no_notation", "").partition(":=")[2].strip() or expected
            groups[shape(hint)].append(cid)
            tasks[cid] = dict(package=str(package), module=module, expected=expected, hint=hint,
                              lock=stmt["sha256"], name="rosetta_" + digest(cid)[:16],
                              review=risks(inventory[cid]["excerpt"], hint, receipt.get("defaults")),
                              reading=verbalize(hint), path=lengths[cid],
                              deps=sorted(graph[cid] & tasks.keys()))
    needed = set(tasks)
    for wave in reversed(layers):
        for cid in wave:
            if cid in needed:
                needed.update(graph[cid])
    layers = [[cid for cid in wave if cid in tasks] for wave in layers]
    return dict(tasks=tasks, root=str(root), selected=sorted(wanted), recheck=sorted(needed),
                correspondence=assessments, waves=[wave for wave in layers if wave], blocked=blocked,
                generalize=[ids for ids in groups.values() if len(ids) > 1])


def recover_controlled(root, claims, initial):
    """Replan after each repair. Never silently modify an old proof or a different scope."""
    from correspondence.project import repair
    seen, events = set(), []
    while True:
        for cid, reason in initial["blocked"].items():
            if reason != "correspondence discrepancy":
                continue
            finding = initial["correspondence"][cid]
            key = (cid, finding["binding"]["statement"], finding.get("proposal"))
            if not key[2] or key in seen:
                continue
            seen.add(key)
            try:
                affected = repair(root, cid, automatic_scope=set(initial["selected"]))
            except ValueError as exc:
                events.append(dict(claim=cid, deferred=str(exc)))
                # A deferred replay may still have added a bound assessment.
                initial = plan(root, claims)
                break
            events.append(dict(claim=cid, previous=key[1], rechecked=affected))
            initial = plan(root, claims)
            break
        else:
            return initial, events


def independent(package, source, declarations):
    """New pinned process with no portfolio code. Reject even successful runs with extra axioms."""
    pin = (package/"lean-toolchain").read_text(encoding="utf-8-sig").strip()
    env = dict(os.environ, ELAN_TOOLCHAIN=pin, GIT_ALLOW_PROTOCOL="file", MATHLIB_NO_CACHE_ON_UPDATE="1")
    lake = select_lake(package, pin, env, sys.stderr, offline=True)
    checks = "\n".join(f"example : {ty} := {name}\n#print axioms {name}" for name, ty in declarations)
    proc = subprocess.run([*lake, "env", "lean", "--stdin"], cwd=package, env=env,
                          input=source+"\n"+checks+"\n", text=True, capture_output=True, timeout=600)
    if proc.returncode or re.search(r"\b(?:warning|error):", proc.stdout + proc.stderr):
        raise ValueError("Assembly rejected: " + (proc.stdout+proc.stderr)[:1600])
    return {name: axiom_report(proc.stdout, name) for name, _ in declarations}


class LocalIndex:
    """Delay the expensive initial scan until an inexpensive wave actually stalls."""
    def __init__(self, package, path):
        self.package, self.path = package, path
        self.lock = threading.Lock()
        self.ready = False

    def get(self):
        with self.lock:
            if not self.ready:
                roots = [self.package]
                mathlib = self.package/".lake/packages/mathlib/Mathlib"
                if mathlib.is_dir():
                    roots.append(mathlib)
                try:
                    db = Index(self.path)
                    db.refresh(roots)
                    db.db.close()
                except sqlite3.OperationalError as error:
                    if "no such module" not in str(error):
                        raise
                    print("SQLite FTS5 unavailable. Continuing without retrieval.", file=sys.stderr)
                    self.path = None
                self.ready = True
            return self.path


def execute(plan_data, workers=1, history=None, index=None, readings=None, quick=False):
    if not 1 <= workers <= 8:
        raise ValueError("Expected 1–8 workers")
    tasks = plan_data["tasks"]
    packages = {t["package"] for t in tasks.values()}
    if len(packages) != 1:
        raise ValueError("Select locked work in exactly one Gate 1 package")
    package = Path(packages.pop())
    def check_correspondence(phase):
        if "root" not in plan_data:
            return {}
        current = workflow.audit_project(Path(plan_data["root"]), ids=plan_data.get("recheck", list(tasks)),
                                         check=True, phase=phase)
        for cid, finding in current.items():
            old = plan_data["correspondence"][cid]
            if finding["binding"] != old["binding"] or finding["audit_sha256"] != old["audit_sha256"]:
                raise RuntimeError(f"{cid}: statement or context changed during proof search")
            workflow.enforce(finding)
        return current

    check_correspondence("before search")
    before = snapshot(package, None)
    imports = "\n".join("import "+m for m in sorted({t["module"] for t in tasks.values()}))
    sessions = [Session(package, f"RosettaDraft{i}", timeout=300) for i in range(workers)]
    solved, results = {}, {}
    if readings:
        alignment = "\n".join(f'example : {tasks[cid]["expected"]} = ({parse_reading(text)}) := rfl'
                              for cid, text in readings.items())
        independent(package, imports + "\n" + alignment, [])

    def worker(session, ids):
        batch = {}
        for offset in range(0, len(ids), 64):
            chunk = ids[offset:offset+64]
            # A wave reads only completed prerequisite declarations. No shared writes.
            deps = set()
            for cid in chunk:
                deps.update(tasks[cid]["deps"])
            for dep in reversed(solved):
                if dep in deps:
                    deps.update(tasks[dep]["deps"])
            context = "\n".join(proof for k, proof in solved.items() if k in deps)
            headers, starts, hints, negations = [], [], [], []
            for cid in chunk:
                task = tasks[cid]
                target = task["expected"]
                headers.append(f'theorem {task["name"]} : {target}')
                use = "".join(f'have pr{i} := {tasks[d]["name"]}; '
                              for i, d in enumerate(task["deps"]))
                starts.append(use + f"unfold {target}; intros")
                hint = task["hint"]
                for name, sign in (("And", "∧"), ("Iff", "↔"), ("LE.le", "≤"), ("LT.lt", "<"),
                                   ("HAdd.hAdd", "+"), ("HMul.hMul", "*"), ("HPow.hPow", "^")):
                    hint = hint.replace(name, sign)
                hints.append(hint)
                negations.append(f"example : ¬ {target}")
            # Negations are leads only. They require the separate Gate 1-bound refutation audit.
            fast = sweep(session, headers + negations, imports, context,
                         starts=starts + ["unfold " + tasks[k]["expected"] for k in chunk],
                         hints=hints + ["¬ (" + h + ")" for h in hints], history=history,
                         scope=[tasks[k]["lock"] for k in chunk])
            for i, cid in enumerate(chunk):
                result = fast[i]
                if fast[len(chunk)+i]["proof"]:
                    result = dict(draft=True, proof=None, negation=fast[len(chunk)+i]["proof"])
                elif not result["proof"] and not quick:
                    result = search(session, headers[i], imports, context, history=history,
                                    index=index.get() if isinstance(index, LocalIndex) else index,
                                    start=starts[i], hint=hints[i], scope=tasks[cid]["lock"])
                if result["proof"]:
                    result["source"] = headers[i] + " := by\n  " + "\n  ".join(result["proof"]) + "\n"
                batch[cid] = result
        return batch

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for wave in plan_data["waves"]:
                ready = []
                for cid in wave:
                    if not set(tasks[cid]["deps"]) <= solved.keys():
                        results[cid] = dict(draft=True, proof=None, blocked="unresolved prerequisite")
                    else:
                        ready.append(cid)
                futures = [pool.submit(worker, s, ready[i::workers]) for i, s in enumerate(sessions) if i < len(ready)]
                for future in futures:
                    results.update(future.result())
                for cid in ready:
                    if results[cid].get("source"):
                        solved[cid] = results[cid].pop("source")
    finally:
        for session in sessions:
            session.close()
    source = imports + "\n" + "\n".join(solved.values())
    declarations = [(tasks[c]["name"], tasks[c]["expected"]) for c in solved]
    axioms = independent(package, source, declarations) if solved else {}
    correspondence = check_correspondence("after draft assembly")
    if snapshot(package, None) != before:
        raise RuntimeError("Package changed during proof search. Discarding all drafts.")
    return dict(draft=True, correspondence=correspondence, results={k: results[k] for k in tasks}, assembly=source, axioms=axioms,
                locks={k: v["lock"] for k, v in tasks.items()}, requires_audit=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("claims", nargs="*")
    cli.add_argument("--workers", type=int, choices=range(1, 9), default=1)
    cli.add_argument("--history", type=Path)
    cli.add_argument("--index", type=Path)
    cli.add_argument("--readings", type=Path)
    cli.add_argument("--quick", action="store_true")
    cli.add_argument("--run", action="store_true", help="Search the selected trusted Gate 1 statements")
    cli.add_argument("--repair-controlled", action="store_true",
                     help="Before search, repair eligible canonical-English drafts and relock dependents")
    args = cli.parse_args()
    if args.repair_controlled and not args.run:
        cli.error("--repair-controlled requires --run")
    root = args.project.resolve()
    initial = plan(root, args.claims)
    repairs = []
    if args.repair_controlled:
        initial, repairs = recover_controlled(root, args.claims, initial)
    result = initial
    if args.run and initial["tasks"]:
        package = Path(next(iter(initial["tasks"].values()))["package"])
        cache = package/".lake"/"rosetta"
        cache.mkdir(exist_ok=True, parents=True)
        if args.index and not args.index.is_file():
            cli.error("Build the specified index first with premises.py")
        database = args.index or LocalIndex(package, cache/"index.db")
        result = execute(initial, args.workers, args.history or cache/"history.db", database,
                         json.loads(args.readings.read_bytes()) if args.readings else None, args.quick)
        if plan(root, args.claims) != initial:
            raise RuntimeError("Statement lock or plan changed during search")
        for cid, finding in result["correspondence"].items():
            workflow.persist(root, cid, {k: v for k,v in finding.items() if k != "history"})
        result["blocked"] = initial["blocked"]
        result["review"] = {k: t["review"] for k,t in initial["tasks"].items()}
    if repairs:
        result["repairs"] = repairs
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
