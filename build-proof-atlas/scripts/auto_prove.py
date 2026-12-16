"""Schedule Gate 1 obligations and return draft proofs plus an independent assembly check."""
import argparse
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import graphlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time

import atlas
from correspondence import workflow
from alignment import risks, parse_reading, verbalize
from audit_lean import axiom_report
from check_lean import select_lake
from draft_lean import snapshot
from pool import DraftPool, capacity, resources
from premises import shape, Index
from proof_search import digest, sweep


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


def execute(plan_data, workers=1, history=None, index=None, readings=None, quick=False,
            *, backend="auto", pool=None, memory_mb=None, lean_threads=None,
            batched=False, draft_heartbeats=None):
    """Run one locked plan. A supplied DraftPool can be kept warm across calls."""
    if batched and quick:
        raise ValueError("Choose either a quick sweep or batched refinement")
    if draft_heartbeats is None and batched:
        draft_heartbeats = 10000
    if draft_heartbeats is not None and (type(draft_heartbeats) is not int or not 1000 <= draft_heartbeats <= 200000):
        raise ValueError("Expected a draft budget of 1000–200000 heartbeats")
    tasks = plan_data["tasks"]
    packages = {t["package"] for t in tasks.values()}
    if len(packages) != 1:
        raise ValueError("Select locked work in exactly one Gate 1 package")
    package = Path(packages.pop()).resolve()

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
    order = [cid for wave in plan_data["waves"] for cid in wave]
    closures = {}
    for cid in order:
        deps = tasks[cid]["deps"]
        if cid in closures or not set(deps) <= closures.keys():
            raise ValueError("Plan order does not match prerequisites")
        closures[cid] = frozenset(deps).union(*(closures[d] for d in deps))
    if set(closures) != tasks.keys():
        raise ValueError("Incomplete plan")
    cfg = resources(workers, backend, memory_mb, plan_data["waves"], quick, lean_threads)
    cfg.update(batched=batched, draft_heartbeats=draft_heartbeats)
    if readings:
        alignment = "\n".join(f'example : {tasks[cid]["expected"]} = ({parse_reading(text)}) := rfl'
                              for cid, text in readings.items())
        independent(package, imports + "\n" + alignment, [])

    def worker(session, chunk, context):
        # Only declarations in the exact transitive prerequisite closure may enter this batch.
        session.context = context
        headers, starts, hints, negations = [], [], [], []
        for cid in chunk:
            task = tasks[cid]
            target = task["expected"]
            headers.append(f'theorem {task["name"]} : {target}')
            use = "".join(f'have pr{i} := {tasks[d]["name"]}; ' for i, d in enumerate(task["deps"]))
            starts.append(use + f"unfold {target}; intros")
            hint = task["hint"]
            for name, sign in (("And", "∧"), ("Iff", "↔"), ("LE.le", "≤"), ("LT.lt", "<"),
                               ("HAdd.hAdd", "+"), ("HMul.hMul", "*"), ("HPow.hPow", "^")):
                hint = hint.replace(name, sign)
            hints.append(hint)
            negations.append(f"example : ¬ {target}")
        # Negations are leads only. They require the separate Gate 1-bound refutation audit.
        locks = [tasks[k]["lock"] for k in chunk]
        fast = sweep(session, headers + negations, imports, context,
                     starts=starts + ["unfold " + tasks[k]["expected"] for k in chunk],
                     hints=hints + ["¬ (" + h + ")" for h in hints], history=history, scope=locks,
                     heartbeats=draft_heartbeats)
        batch, retry = {}, []
        for i, cid in enumerate(chunk):
            result = fast[i]
            if fast[len(chunk)+i]["proof"]:
                result = dict(draft=True, proof=None, negation=fast[len(chunk)+i]["proof"])
            elif not result["proof"] and not quick:
                retry.append(i)
            batch[cid] = result
        if retry:
            from proof_search import batch_refine, introduce_binders, refine
            method = batch_refine if batched else refine
            source = index.get if isinstance(index, LocalIndex) else index
            if not batched and isinstance(index, LocalIndex):
                source = index.get()
            def select(items):
                return [items[i] for i in retry]
            # Anonymous intros hide the original induction variable from named tactics.
            # Keep the cheap pass unchanged and name only explicit outer binders on retry.
            prefixes = [starts[i].removesuffix("intros") + introduce_binders(hints[i]) for i in retry]
            refined = method(session, select(headers), imports, context, starts=prefixes,
                             hints=select(hints), history=history, scopes=select(locks),
                             index=source, **({"heartbeats": draft_heartbeats} if batched else {}))
            for i, result in zip(retry, refined):
                result["attempts"] += fast[i]["attempts"]
                batch[chunk[i]] = result
        for i, cid in enumerate(chunk):
            if batch[cid]["proof"]:
                batch[cid]["source"] = headers[i] + " := by\n  " + "\n  ".join(batch[cid]["proof"]) + "\n"
        return batch

    draft_pool = pool or DraftPool()
    start = time.perf_counter()
    with draft_pool.run_lock:
        try:
            base = draft_pool.prepare(package, imports, quick, cfg, backend == "auto",
                                      {k:t["lock"] for k,t in tasks.items()})
            solved, results = dispatch(tasks, order, closures, draft_pool.sessions, worker, cfg)
            delta = draft_pool.metrics() - base
            cfg.update({k: delta[k] for k in ("starts", "sent_bytes", "received_bytes", "context_hits")})
            cfg.update(delta)
            # Always leave room for a separate, fresh verifier under pressure.
            reserve = 1024 if quick else 1536
            if pool is not None and backend == "auto" and solved and capacity()[1] < reserve:
                draft_pool.close()
                cfg["released_before_check"] = True
        finally:
            if pool is None:
                draft_pool.close()
    cfg["search_s"] = time.perf_counter() - start
    check_started = time.perf_counter()
    source = imports + "\n" + "\n".join(solved[c] for c in order if c in solved)
    declarations = [(tasks[c]["name"], tasks[c]["expected"]) for c in order if c in solved]
    axioms = independent(package, source, declarations) if solved else {}
    cfg["independent_s"] = time.perf_counter() - check_started
    correspondence = check_correspondence("after draft assembly")
    if snapshot(package, None) != before:
        draft_pool.close()
        raise RuntimeError("Package changed during proof search. Discarding all drafts.")
    return dict(draft=True, correspondence=correspondence, results={k: results[k] for k in tasks}, assembly=source, axioms=axioms,
                locks={k: v["lock"] for k, v in tasks.items()}, requires_audit=True, pool=cfg)


def dispatch(tasks, order, closures, sessions, worker, cfg):
    """Keep busy lanes fed without a wave barrier. Only the coordinator publishes results."""
    solved, results, inflight, retries = {}, {}, {}, defaultdict(int)
    remaining = {k: len(tasks[k]["deps"]) for k in tasks}
    children = defaultdict(list)
    for k in tasks:
        for d in tasks[k]["deps"]:
            children[d].append(k)
    ready = {k for k in tasks if not remaining[k]}
    free = set(range(len(sessions)))
    recent = {i: frozenset() for i in free}
    cfg.update(batches=0, retries=0, peak_busy=0, pressure_events=0)
    target = 64

    def finish(items):
        todo = list(items.items())
        while todo:
            cid, result = todo.pop()
            if result.get("source"):
                solved[cid] = result.pop("source")
            results[cid] = result
            for child in children[cid]:
                remaining[child] -= 1
                if not remaining[child]:
                    if set(tasks[child]["deps"]) <= solved.keys():
                        ready.add(child)
                    else:
                        todo.append((child, dict(draft=True, proof=None, blocked="unresolved prerequisite")))

    with ThreadPoolExecutor(max_workers=len(sessions)) as executor:
        while ready or inflight:
            # Let running jobs drain when another workload consumes the reserve.
            throttle = len(sessions) > 1 and capacity()[1] < 512
            if throttle:
                cfg["pressure_events"] += 1
            while free and ready and (not throttle or not inflight):
                ranked = sorted(ready, key=lambda k: (-tasks[k].get("path", 1), k))
                first = ranked[0]
                deps = closures[first]
                slot = min(free, key=lambda i: (-len(recent[i] & deps), i))
                peers = [k for k in ranked if closures[k] == deps and not retries[k]]
                if retries[first]:
                    chunk = [first]  # isolate bad examples after any failed batch
                else:
                    splits = len(free) if len(peers) > 1 else 1
                    size = min(target, (len(peers)+splits-1)//splits)
                    chunk = peers[:size]
                ready.difference_update(chunk)
                free.remove(slot)
                recent[slot] = deps
                context = "\n".join(solved[k] for k in order if k in deps)
                launched = time.perf_counter()
                future = executor.submit(worker, sessions[slot], chunk, context)
                inflight[future] = (slot, chunk, launched)
                cfg["batches"] += 1
                cfg["peak_busy"] = max(cfg["peak_busy"], len(inflight))
            done, _ = wait(inflight, return_when=FIRST_COMPLETED)
            for future in done:
                slot, chunk, launched = inflight.pop(future)
                free.add(slot)
                try:
                    finish(future.result())
                    # Aim for sub-second work-stealing granularity after seeing the first batch.
                    elapsed = time.perf_counter() - launched
                    if len(chunk) >= 4:
                        target = max(2, min(64, round(len(chunk)/max(elapsed, .001))))
                except (RuntimeError, OSError, TimeoutError, MemoryError) as exc:
                    if "Package changed" in str(exc):
                        raise
                    for k in chunk:
                        if retries[k]:
                            finish({k: dict(draft=True, proof=None, error=str(exc)[:500] or type(exc).__name__)})
                        else:
                            retries[k] += 1
                            cfg["retries"] += 1
                            ready.add(k)
    if len(results) != len(tasks):
        raise RuntimeError("Incomplete dependency scheduling")
    return solved, results


def request(args, claims, pool=None):
    root = args.project.resolve()
    initial = plan(root, claims)
    repairs = []
    if args.repair_controlled:
        initial, repairs = recover_controlled(root, claims, initial)
    result = initial
    if args.run and initial["tasks"]:
        package = Path(next(iter(initial["tasks"].values()))["package"])
        cache = package/".lake"/"rosetta"
        cache.mkdir(exist_ok=True, parents=True)
        if args.index and args.semantic:
            raise ValueError("Choose one of --index and --semantic")
        database = args.semantic or args.index
        if database and not database.is_file():
            raise ValueError("Build the specified index first")
        if not database:
            semantic = cache/"semantic.db"
            if semantic.is_file():
                database = semantic
            elif not getattr(args, "batched", False):
                database = LocalIndex(package, cache/"index.db")
        result = execute(initial, args.workers, args.history or cache/"history.db", database,
                         json.loads(args.readings.read_bytes()) if args.readings else None, args.quick,
                         backend=args.backend, memory_mb=args.memory_mb, pool=pool, lean_threads=args.lean_threads,
                         batched=getattr(args, "batched", False), draft_heartbeats=getattr(args, "draft_heartbeats", None))
        if plan(root, claims) != initial:
            raise RuntimeError("Statement lock or plan changed during search")
        for cid, finding in result["correspondence"].items():
            workflow.persist(root, cid, {k: v for k,v in finding.items() if k != "history"})
        result["blocked"] = initial["blocked"]
        result["review"] = {k: t["review"] for k,t in initial["tasks"].items()}
    if repairs:
        result["repairs"] = repairs
    return result


def serve(args, lines, output):
    """Trusted local input only. Each request repeats all lock checks and final verification."""
    with DraftPool() as pool:
        for line in lines:
            try:
                query = json.loads(line)
                if query == {"reset": True}:
                    pool.close()
                    result = dict(reset=True)
                else:
                    if not isinstance(query, dict) or set(query) - {"claims"}:
                        raise ValueError("Expected an optional list of claim IDs")
                    claims = query.get("claims", args.claims)
                    if not isinstance(claims, list) or not all(isinstance(k, str) for k in claims):
                        raise ValueError("Expected an array of strings")
                    if args.claims and (not claims or not set(claims) <= set(args.claims)):
                        raise ValueError("Request exceeds selected claims")
                    result = request(args, claims, pool)
            except (KeyError, ValueError, OSError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as exc:
                pool.close()
                result = dict(draft=True, error=str(exc), requires_audit=True)
            print(json.dumps(result, ensure_ascii=False), file=output, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("claims", nargs="*")
    cli.add_argument("--workers", type=int, default=0, help="0 for automatic sizing or a maximum of 1–64")
    cli.add_argument("--backend", choices=("auto", "shared", "lsp"), default="auto")
    cli.add_argument("--lean-threads", type=int, help="set the shared Lean runtime thread ceiling separately")
    cli.add_argument("--memory-mb", type=int, help="advisory draft admission budget in MiB")
    cli.add_argument("--semantic", type=Path, help="built semantic index")
    cli.add_argument("--history", type=Path)
    cli.add_argument("--index", type=Path)
    cli.add_argument("--readings", type=Path)
    style = cli.add_mutually_exclusive_group()
    style.add_argument("--quick", action="store_true")
    style.add_argument("--batched", action="store_true", help="sweep, decomposition and retrieval without individual branching")
    cli.add_argument("--draft-heartbeats", type=int, help="limit each initial sweep example (also batch refinement with --batched)")
    cli.add_argument("--run", action="store_true", help="Search the selected trusted Gate 1 statements")
    cli.add_argument("--repair-controlled", action="store_true",
                     help="Before search, repair eligible canonical-English drafts and relock dependents")
    cli.add_argument("--serve", action="store_true", help="read locked requests as JSON lines, reusing one pool")
    args = cli.parse_args()
    if args.draft_heartbeats is not None and not 1000 <= args.draft_heartbeats <= 200000:
        cli.error("--draft-heartbeats must be in 1000–200000")
    if args.repair_controlled and not args.run:
        cli.error("--repair-controlled requires --run")
    if args.serve and not args.run:
        cli.error("--serve requires --run")
    if args.serve:
        serve(args, sys.stdin, sys.stdout)
    else:
        print(json.dumps(request(args, args.claims), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
