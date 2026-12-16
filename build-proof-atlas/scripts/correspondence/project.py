"""Install and repair simple controlled declarations, preserving every historical proof receipt."""
import copy
import hashlib
import json
from pathlib import Path
import re

import atlas
import audit_lean
import author_review as review
from . import workflow


def store_lock(root, receipt, package):
    key = review.digest(receipt)
    rel = f"evidence/contract-{key}.json"
    path = atlas.local(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    atlas.atomic(path, (json.dumps(receipt, ensure_ascii=False, indent=2)+"\n").encode())
    return dict(audit=rel, package=package, expected=receipt["expected"])


def install(root, package, ids):
    """Add new files only, in an existing trusted Lake package with a Statements library."""
    with review.project_lock(root):
        initial = (root/"project.json").read_bytes()
        p = json.loads(initial)
        claims = {c["id"]: c for c in atlas.manuscript_claims(root, p)}
        pkg = atlas.local(root, package)
        specs, files = {}, {}
        for cid in ids or claims:
            w = p.setdefault("work", {}).get(cid, {})
            if w.get("statement_check") or w.get("closure") or w.get("refutation"):
                continue
            try:
                contract = workflow.translate(workflow.body(claims[cid]))
            except ValueError:
                if ids:
                    raise
                continue
            name = "Source"+review.digest(cid)[:16]
            module = "Statements."+name
            lock = "Lock"+name+".lean"
            files[atlas.local(pkg, "Statements/"+name+".lean")] = (
                f"import Std\nnamespace RosettaSource\ndef {name} : Prop := {contract.lean()}\nend RosettaSource\n")
            files[atlas.local(pkg, lock)] = f"import {module}\n"
            specs[cid] = dict(contract=lock, target=[module], expected="RosettaSource."+name,
                              statement_only=True, statements=["Statements"], project_policy=p)
        if not specs:
            return []
        created = []
        try:
            for path, text in files.items():
                path.parent.mkdir(exist_ok=True)
                with path.open("x", encoding="utf-8", newline="\n") as f:
                    created.append(path)
                    f.write(text)
            results = audit_lean.audit_batch(pkg, list(specs.values()))
            if len(results) != len(specs):
                raise ValueError("missing generated statements")
            for cid, r in zip(specs, results):
                w = p["work"].setdefault(cid, {})
                w.update(status="drafted", statement_check=store_lock(root, r, package))
                assessment = workflow.assess(root, p, claims[cid], w, r,
                                             check=True, phase="first translation", save=True)
                workflow.enforce(assessment)
            if (root/"project.json").read_bytes() != initial:
                raise ValueError("project changed during statement compilation")
            atlas.atomic(root/"project.json", (json.dumps(p, ensure_ascii=False, indent=2)+"\n").encode())
        except BaseException:
            for path in created:
                if path.is_file() and path.read_text(encoding="utf-8") == files[path]:
                    path.unlink()
            raise
        return list(specs)


def affected(root, p, cid, changed):
    """Union manuscript dependencies, closure receipts and checked Lean module imports."""
    edges = review.read(atlas.local(root, p["reader"]), {}).get("dependencies", []) if p.get("reader") else []
    invalid = {cid}
    for k, w in p["work"].items():
        if changed in w.get("checked_inputs", {}):
            invalid.add(k)
        gate = w.get("statement_check")
        if gate:
            previous = review.read(atlas.local(root, gate["audit"]), {})
            if changed in {(Path(gate["package"])/f).as_posix() for f in previous["checked_inputs"]}:
                invalid.add(k)
        edges.extend(dict(claim=k, prerequisite=a) for a in w.get("assumes", []))
    while True:
        stale = {d["claim"] for d in edges if d["prerequisite"] in invalid} - invalid
        if not stale:
            return sorted(invalid & p["work"].keys())
        invalid.update(stale)


def repair(root, cid, *, smt=False, automatic_scope=None):
    """Single transaction. Do not edit arbitrary Lean, relax assumptions or erase history."""
    with review.project_lock(root):
        initial = (root/"project.json").read_bytes()
        p = json.loads(initial)
        claims = {c["id"]: c for c in atlas.manuscript_claims(root, p)}
        w = p["work"][cid]
        if not w.get("statement_check") or w.get("refutation"):
            raise ValueError("repair needs a Gate 1 statement and no active refutation")
        receipt = atlas.current_statement_audit(root, cid, w)[0]
        d = workflow.assess(root, p, claims[cid], w, receipt, smt=smt, check=True, save=True,
                            phase="before repair")
        if d["status"] != "separated" or not d.get("proposal") or d["origin"] != "controlled manuscript":
            raise ValueError("no kernel-separated, source-grounded repair")
        package = w["statement_check"]["package"]
        pkg = atlas.local(root, package)
        rec = next(c for c in receipt["statement"]["constants"] if c["name"] == receipt["expected"])
        if not rec["file"].startswith("Statements/") or rec["lines"][0] != rec["lines"][1]:
            raise ValueError("only an isolated single-line declaration in Statements/ can be rewritten")
        file = atlas.local(pkg, rec["file"])
        old = file.read_bytes()
        if hashlib.sha256(old).hexdigest() != receipt["checked_inputs"][rec["file"]]:
            raise ValueError("statement changed during replay")
        lines = old.decode("utf-8").splitlines(keepends=True)
        pos = rec["lines"][0]-1
        m = re.fullmatch(r"(\s*def\s+[\w.']+\s*:\s*Prop\s*:=\s*)([^\r\n]+)(\r?\n)?", lines[pos])
        if not m or "--" in m[2] or "/-" in m[2]:
            raise ValueError("preserve nontrivial declarations and comments")
        lines[pos] = m[1]+d["proposal"]+(m[3] or "")
        updated = "".join(lines).encode()
        changed = file.relative_to(root).as_posix()
        stale = affected(root, p, cid, changed)
        if automatic_scope is not None:
            if any(k not in automatic_scope or p["work"][k].get("status") != "drafted" for k in stale):
                raise ValueError("automatic repair would change an unselected or nondraft claim")
            if (d.get("text_witness") != "exact" or d["context"]["anchors"]
                    or d["context"]["missing_or_ambiguous"] or d["concerns"]["paper"] or d["defaults"]
                    or d.get("readers") or d.get("transport")):
                raise ValueError("automatic repair needs a self-contained, unambiguous exact source")
        saved = {k: copy.deepcopy(p["work"][k]) for k in stale}
        specs = {}
        for k, checkpoint in saved.items():
            gate = checkpoint.get("statement_check")
            if not gate or gate["package"] != package or checkpoint.get("refutation"):
                raise ValueError(f"{k}: need a local Gate 1 contract without refutation to regenerate")
            prior = review.read(atlas.local(root, gate["audit"]), {})
            specs[k] = dict(contract=prior["contract"], target=prior.get("targets", []),
                            expected=gate["expected"], statements=prior["statements"], statement_only=True,
                            witness=(prior.get("hypotheses") or {}).get("declaration"), project_policy=p)
        folder = workflow.directory(root, cid)
        folder.mkdir(exist_ok=True, parents=True)
        backup = dict(checkpoints=saved, path=changed, original=old.decode("utf-8"),
                      binding=d["binding"], proposal=d["proposal"])
        atlas.atomic(folder/(review.digest(backup)+".backup"), json.dumps(backup).encode())
        atlas.atomic(file, updated)
        try:
            receipts = audit_lean.audit_batch(pkg, list(specs.values()))
            if len(receipts) != len(stale):
                raise ValueError("incomplete re-audit")
            for k, receipt in zip(stale, receipts):
                target = p["work"][k]
                for field in ("closure", "assumes", "checked_inputs", "run_log", "distilled", "step_map",
                              "assembly", "subproofs", "lean", "scope", "structured", "sketch"):
                    target.pop(field, None)
                target.update(status="drafted", statement_check=store_lock(root, receipt, package),
                              step="Statement rechecked after repair", next="Regenerate proof and repeat audit.")
                result = workflow.assess(root, p, claims[k], target, receipt, check=True, save=True,
                                         phase="relocked after repair")
                workflow.enforce(result)
                if k == cid and automatic_scope is not None and not result["controlled_match"]:
                    raise ValueError("repair did not recover a clean controlled match")
                if k == cid and result.get("reference") != d["reference"]:
                    raise ValueError("reference changed during repair")
            if (root/"project.json").read_bytes() != initial or file.read_bytes() != updated:
                raise ValueError("concurrent change during repair")
            atlas.manuscript_claims(root, p)
            atlas.atomic(root/"project.json", (json.dumps(p, ensure_ascii=False, indent=2)+"\n").encode())
        except BaseException:
            if file.read_bytes() == updated:
                atlas.atomic(file, old)
            raise
        return stale
