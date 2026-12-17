"""Project-local correspondence evidence and optional human decisions."""
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

BADGE = "Author reviewed the theorem statement proved in Lean"
ADVICE = {"match": "Recommend approval", "difference": "Report a difference", "unsure": "Hold approval for clarification"}
REFUTED_ADVICE_TITLE = "Review counterexample against the manuscript"
REFUTED_ADVICE = ("Lean proves the negation of this formal statement. Review the counterexample against the manuscript "
                  "to decide whether the formalization or the paper needs revision.")
# How each compared case relates to the paper. Every kind except "agrees" counts as a difference.
KINDS = ("agrees", "added hypothesis", "restriction", "chosen reading", "other form", "stronger", "weaker conclusion")
CONFIRMATION_KINDS = ("chosen reading", "added hypothesis", "restriction")


def differences(analysis):
    """The non-agreeing cases, or None when some case predates classification."""
    cases = (analysis or {}).get("cases", [])
    if not all("kind" in row for row in cases):
        return None
    return [row for row in cases if row["kind"] != "agrees"]


def validate_analysis(analysis, result, require_kinds=False):
    def present(obj, fields):
        return isinstance(obj, dict) and all(isinstance(obj.get(k), str) and obj[k].strip() for k in fields)

    if not present(analysis, ("summary", "scope", "advice")):
        raise ValueError("Supply a comparison summary, its scope and claim-specific author advice")
    cases = analysis.get("cases")
    if not isinstance(cases, list) or not cases or not all(present(row, ("case", "paper", "lean", "why")) for row in cases):
        raise ValueError("Explain at least one case with its paper claim, Lean claim and mathematical justification")
    if any(row.get("kind", KINDS[0]) not in KINDS or require_kinds and "kind" not in row for row in cases):
        raise ValueError("Give each case a kind: " + ", ".join(KINDS))
    for row in cases:
        if "needs_author_confirmation" in row:
            if type(row["needs_author_confirmation"]) is not bool:
                raise ValueError("Case needs_author_confirmation must be a boolean")
            if row["needs_author_confirmation"] and row.get("kind") not in CONFIRMATION_KINDS:
                raise ValueError(
                    "needs_author_confirmation may only be set on chosen reading, added hypothesis, or restriction cases"
                )
    if result == "match" and any(row.get("kind") == "weaker conclusion" for row in cases):
        raise ValueError("A weaker conclusion cannot be recorded as a match; use difference or unsure")
    if (result != "match" or "suggested_feedback" in analysis) and not present(analysis, ("suggested_feedback",)):
        raise ValueError("Supply suggested feedback the author can use to describe the difference or question")


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def read(path, default):
    return json.loads(path.read_bytes()) if path.exists() else default


def review_url(cid):
    return "review/" + digest(cid) + ".html"


def bindings(project, claim, audit):
    paper = {k: project.get(k) for k in ("edition", "publication", "tex", "pdf")}
    paper.update({k: claim[k] for k in ("id", "file", "line", "excerpt")})
    translation = project.get("work", {}).get(claim["id"], {}).get("cme")
    if translation is not None:
        paper["cme"] = translation
    profile = project.get("work", {}).get(claim["id"], {}).get("cme_profile")
    if profile is not None:
        paper["cme_profile"] = profile
    statement = (audit or {}).get("statement", {})
    inputs = (audit or {}).get("checked_inputs", {})
    return dict(paper=digest(paper), statement=statement.get("sha256"),
                expected=(audit or {}).get("expected"), toolchain=(audit or {}).get("toolchain"),
                manifest=inputs.get("lake-manifest.json"))


def history(root, cid):
    book = read(root / "reviews.json", {"version": 1, "claims": {}})
    if book.get("version") != 1:
        raise ValueError("Unknown reviews.json version")
    return book["claims"].get(cid, [])


DIVERGENCE_BADGE = "Statement Verified · Proof Diverges"
DIVERGENCE_NOTE = ("The Lean proof establishes the same theorem statement, but does not follow the manuscript's proof. "
                   "This could mean the agent took a Lean/Mathlib shortcut on a valid paper argument, or that it "
                   "encountered an unstated assumption or gap in the manuscript's proof.")
RETRY_PROOF = "Re-formalize this claim following the manuscript’s actual argument and repeat the independent audit."
PROOF_ROUTES = ("aligned", "different route", "supplied", "unresolved")


def validate_author_decision(decision):
    if not isinstance(decision, dict) or any(
        not isinstance(decision.get(k), str) or not decision[k].strip()
        for k in ("key", "question", "case", "choices")
    ):
        raise ValueError("Give a shared decision key, question, concrete case and consequences of the choices")


def validate_proof_alignment(finding, binding):
    if not isinstance(finding, dict) or not binding or finding.get("binding") != binding:
        raise ValueError("Proof or manuscript evidence changed; repeat the proof comparison")
    if finding.get("route") not in PROOF_ROUTES:
        raise ValueError("Choose a proof route: " + ", ".join(PROOF_ROUTES))
    fields = ["summary", "paper_refs", "lean_refs"]
    if finding["route"] == "unresolved":
        fields.append("next")
        if finding.get("actor") not in ("Author", "Proof agent"):
            raise ValueError("Give the unresolved proof question an actor")
    if any(not isinstance(finding.get(k), str) or not finding[k].strip() for k in fields):
        raise ValueError("Supply proof findings and references for both arguments")
    if "author_decision" in finding:
        validate_author_decision(finding["author_decision"])
    if "strategy_diff" in finding:
        diff = finding["strategy_diff"]
        if (finding["route"] != "different route" or not isinstance(diff, dict)
                or any(not isinstance(diff.get(k), str) or not diff[k].strip()
                       for k in ("manuscript_approach", "lean_approach"))
                or ("pivot_point" in diff and (not isinstance(diff["pivot_point"], str) or not diff["pivot_point"].strip()))):
            raise ValueError("A divergent strategy diff requires both approaches and an optional pivot point")
    steps = finding.get("steps")
    if not isinstance(steps, list) or not steps or any(
        not isinstance(step, dict) or any(not isinstance(step.get(k), str) or not step[k].strip()
                                          for k in ("paper", "lean", "finding")) for step in steps
    ):
        raise ValueError("Describe the paper step, Lean derivation and finding for each consequential inference")


def latest_retry(events):
    for event in reversed(events):
        if event["decision"] == "accept_statement":
            return None
        if event["decision"] == "retry_proof":
            return event
    return None


def retry_completed(request, comparison):
    if comparison.get("completed_retry_id") == request["id"]:
        return True
    # Also recognize an aligned comparison saved before completion IDs were recorded.
    proof = comparison.get("proof_alignment") or {}
    return (proof.get("route") == "aligned" and bool(proof.get("binding"))
            and proof["binding"] != request.get("proof_binding"))


def packet(root, project, claim, work, audit, comparison, events, checked, statement_checked=False,
           *, conditional=False, assumes=(), basis=None, proof_metrics=None,
           distilled=None, undistilled=False, supplement_url="", step_verification=None, detached_proof=(None, None)):
    from atlas import current_refutation, statement_defaults
    from audit_lean import axiom_profile as format_axiom_profile
    has_audit = bool(checked or conditional or statement_checked)
    defaults = statement_defaults(audit) if has_audit else []
    axiom_prof = ""
    if audit and has_audit and "axioms" in audit:
        axiom_prof = audit.get("axiom_profile") or format_axiom_profile(audit["axioms"])
    ext_pkgs = list((audit or {}).get("external_packages") or []) if has_audit else []
    noncomp = sorted(c["name"] for c in (audit or {}).get("statement", {}).get("constants", [])
                     if c.get("noncomputable")) if has_audit else []
    keys = bindings(project, claim, audit)
    has_statement = bool(has_audit and keys["statement"])
    current = comparison and comparison.get("bindings") == keys and has_statement
    proof_binding = None
    if (checked or conditional) and has_statement:
        proof_binding = digest([keys, audit["declaration"], audit["checked_inputs"], audit.get("assumes", []),
                                (work.get("closure") or {}).get("package"), detached_proof]
                               + ([audit["axiom_ledger"]] if audit.get("axiom_ledger") else []))
    proof = (comparison or {}).get("proof_alignment") if current else None
    if proof is not None:
        if not isinstance(proof, dict):
            raise ValueError("Invalid proof alignment record")
        if proof.get("binding") == proof_binding and proof_binding:
            validate_proof_alignment(proof, proof_binding)
        else:
            proof = None
    fields = ("paper_reading", "lean_reading", "paper_refs", "lean_refs")
    if current:
        if comparison.get("result") not in ("match", "difference", "unsure") or any(
                not isinstance(comparison.get(k), str) or not comparison[k].strip() for k in fields):
            raise ValueError(f"{claim['id']}: incomplete independent comparison")
        if comparison["result"] != "match" and not all(comparison.get(k) for k in ("issue", "actor", "next")):
            raise ValueError(f"{claim['id']}: give the difference, next actor and resolution")
        if "needs_author_confirmation" in comparison and type(comparison["needs_author_confirmation"]) is not bool:
            raise ValueError(f"{claim['id']}: needs_author_confirmation must be a boolean")
    comp = comparison if current else {}
    view = dict(bindings=keys, excerpt=claim["excerpt"], edition=project["edition"],
                **{k:comp.get(k, "") for k in fields})
    from correspondence.cme import reading
    item = reading(claim, work)
    if item:
        view["cme"] = item
    if "analysis" in comp:
        validate_analysis(comp["analysis"], comp["result"])
        view.update(analysis=comp["analysis"], result=comp["result"])
    if comp.get("author_decision"):
        view["author_decision"] = comp["author_decision"]
    if comp.get("needs_author_confirmation"):
        view["needs_author_confirmation"] = True
    stronger = comp.get("stronger_result", "")
    if "stronger_result" in comp and (comp["result"] != "match" or not isinstance(stronger,str) or not stronger.strip()):
        raise ValueError("Use a stronger-result note only for a match and describe the extra conclusion")
    version = digest(view)
    latest = events[-1] if events else {}
    strategy_key = digest([version, proof]) if proof else None
    strategy_event = next((e for e in reversed(events) if e.get("strategy_key") == strategy_key
                           and strategy_key and e["decision"] in ("accept_statement", "retry_proof")), {})
    last = next((e for e in reversed(events) if e["decision"] in ("approve", "difference")
                 or (e["decision"] == "accept_statement" and e == strategy_event)), {})
    resolved = comp.get("resolves", []) if comp.get("resolution") else []
    outstanding = [e for e in events if e["decision"] == "difference" and e["id"] not in resolved]
    machine_issue = (comparison or {}).get("result") in ("difference", "unsure")
    disputed = bool(outstanding or machine_issue)
    original_view = {k:v for k,v in view.items() if k not in ("analysis","result")}
    prior_readings = ("analysis" in view and last.get("view") == original_view and
                      last.get("version") == digest(original_view))
    statement_approved = (has_statement and comp.get("result") == "match" and not disputed
                          and last.get("decision") in ("approve", "accept_statement") and (last.get("version") == version or prior_readings))
    approved = bool(checked and statement_approved)
    preapproved = bool((statement_checked or conditional) and not checked and statement_approved)
    raw_confirmation = bool(
        comp.get("needs_author_confirmation")
        or any(row.get("needs_author_confirmation") for row in comp.get("analysis", {}).get("cases", []))
    )
    needs_author_confirmation = bool(raw_confirmation and not statement_approved)
    if outstanding:
        issue, actor, step = " · ".join(e["comment"] for e in outstanding), "Proof agent", "Investigate the reported difference and record a resolution."
    elif machine_issue:
        issue, actor, step = (comparison.get(k,"") for k in ("issue","actor","next"))
    elif not has_statement:
        if work.get("status") in ("closed", "conditional"):
            step = ("Refresh the Lean audit for the current sources." if not (checked or conditional)
                    else "Refresh the legacy audit to record statement fingerprints for optional review.")
        elif work.get("statement_check"):
            step = "Refresh the statement audit for the current sources."
        else:
            step = work.get("next") or "Finish the Lean check."
        issue, actor = "", "Proof agent"
    elif not comp:
        issue, actor, step = "", "Proof agent", "Prepare independent paper and Lean readings."
    elif "analysis" not in comp:
        issue, actor, step = "", "Proof agent", "Add the case-by-case justification and recommendation."
    elif needs_author_confirmation:
        issue = "Unattended reading awaits author confirmation."
        actor = "Author"
        step = "Confirm the chosen reading, added hypothesis, or restriction, or report a difference."
    elif conditional:
        if preapproved:
            issue, actor, step = "", "Proof agent", work.get("next") or "Close the assumed prerequisite claims and reassemble."
        else:
            issue, actor, step = "", "Author (optional)", "Review the conditionally proved statement whenever convenient while prerequisites remain open."
    elif not checked:
        if preapproved:
            issue, actor, step = "", "Proof agent", work.get("next") or "Finish the Lean proof."
        else:
            issue, actor, step = "", "Author (optional)", "Review the drafted statement whenever convenient while proof work continues."
    else:
        issue, actor, step = "", "Author (optional)", "Review the comparison whenever convenient."
    attention = []
    for row in differences(comp.get("analysis")) or []:
        attention.append(dict(axis="statement", finding=row["case"] + " · " + row["why"]))
    if machine_issue or outstanding:
        attention.append(dict(axis="statement", finding=issue))
    verification = {}
    if proof and proof["route"] == "aligned":
        verification["proof_alignment"] = "aligned"
    if proof and proof["route"] == "different route":
        diff = proof.get("strategy_diff") or dict(manuscript_approach=proof["steps"][0]["paper"],
                                                 lean_approach=proof["steps"][0]["lean"])
        diff = {k: diff[k] for k in ("manuscript_approach", "lean_approach", "pivot_point") if k in diff}
        accepted = statement_approved and strategy_event.get("decision") == "accept_statement"
        verification.update(proof_alignment="statement_only_accepted" if accepted else "diverges", strategy_diff=diff)
        scope_changes = {"added hypothesis", "restriction", "weaker conclusion", "stronger"}
        if (checked and not disputed and comp.get("result") == "match" and not stronger
                and not any(row.get("kind") in scope_changes for row in comp.get("analysis", {}).get("cases", []))):
            if needs_author_confirmation:
                verification.update(strategy_badge="Statement awaits author confirmation · Proof Diverges",
                                    strategy_note="The proof takes a different route. Accepting statement verification confirms the selected manuscript interpretation.")
            else:
                verification.update(strategy_badge=DIVERGENCE_BADGE, strategy_note=DIVERGENCE_NOTE)
        if not accepted:
            attention.append(dict(axis="proof strategy", finding=proof["summary"]))
    if audit and has_audit and audit.get("axiom_ledger"):
        verification["axiom_ledger"] = audit["axiom_ledger"]
    minimality = None
    if has_audit and audit and work.get("closure") and (checked or conditional):
        from atlas import local
        from audit_lean import definition_metrics
        minimality = audit.get("minimality") or definition_metrics(local(root, _audit_package(work)), audit["checked_inputs"])
        attention.extend(dict(axis="definitions", finding=w) for w in minimality["warnings"])
    require_faithfulness = (project.get("require_faithfulness_audit", False)
                            or (audit or {}).get("require_faithfulness_audit", False))
    audit_pending = bool(require_faithfulness and (checked or conditional) and not proof)
    request = latest_retry(events)
    retry = bool(request and not retry_completed(request, comparison or {}))
    if proof and proof["route"] == "unresolved":
        attention.append(dict(axis="proof strategy", finding=proof["summary"]))
    if audit_pending or retry:
        task = RETRY_PROOF if retry else "Complete the fresh-context statement and proof audit."
        if not disputed and not needs_author_confirmation and proof_binding:
            actor, step = "Proof agent", task
        attention.append(dict(axis="proof strategy", finding=task))
    refutation = None
    if work.get("status") == "refuted":
        receipt, raw = current_refutation(root, claim["id"], work, audit)
        refutation = dict(case=work["refutation"]["case"], declaration=receipt["declaration"],
                          expected=receipt["expected"], audit_sha256=hashlib.sha256(raw).hexdigest(),
                          axiom_profile=format_axiom_profile(receipt["axioms"]))
        attention.append(dict(axis="checked negation", finding=refutation["case"]))
        needs_author_confirmation, preapproved = True, False
        if not outstanding and not machine_issue and comp.get("analysis"):
            issue, actor = "Lean refutes the formal statement.", "Author"
            step = "Review the boundary case and the manuscript interpretation."
    return dict(id=claim["id"], title=claim["title"], view=view, version=version, refutation=refutation,
                verification=verification, needs_attention=attention, minimality=minimality, strategy_key=strategy_key,
                approved_by=last.get("by", ""), audit_pending=audit_pending,
                require_faithfulness_audit=require_faithfulness, retry_proof=retry,
                token=digest([version, comparison, proof_binding, verification, audit_pending, latest.get("id"), checked, bool(conditional), list(assumes),
                              bool(statement_checked), needs_author_confirmation, defaults] + ([refutation] if refutation else [])),
                proof_binding=proof_binding, proof_alignment=proof,
                events=events, defaults=defaults,
                axiom_profile=axiom_prof, external_packages=ext_pkgs, noncomputable_constants=noncomp,
                checked=checked, conditional=bool(conditional), assumes=list(assumes),
                statement_checked=has_audit,
                basis=basis, proof_metrics=proof_metrics,
                distilled=distilled, undistilled=bool(undistilled),
                supplement_url=supplement_url,
                step_verification=step_verification,
                approved=approved, preapproved=preapproved, disputed=disputed,
                needs_author_confirmation=needs_author_confirmation,
                needs_author_confirmation_via=[],
                ready=bool(not refutation and "analysis" in view and comp.get("result")=="match" and not disputed and not audit_pending),
                feedback_open=bool(outstanding), approved_before_analysis=bool((approved or preapproved) and prior_readings),
                stronger_result=stronger if not disputed else "",
                author_scope=last.get("scope_note","") if (approved or preapproved) else "",
                assessment={"match":"Automated comparison found no discrepancy","difference":"Difference found",
                            "unsure":"Interpretation unresolved"}.get(comp.get("result"), "Comparison pending"),
                issue=issue, actor=actor, next=step, resolution=comp.get("resolution",""))


def author_question_groups(entries):
    """Collect shared decisions without applying one claim's approval to another."""
    groups = {}
    affected = {}
    for entry in entries:
        for upstream in entry.get("needs_author_confirmation_via", []):
            affected.setdefault(upstream["id"], []).append(entry["id"])
    for entry in entries:
        cid = entry["id"]
        questions = []
        if entry["actor"] == "Author":
            cases = entry["view"].get("analysis", {}).get("cases", [])
            boundary = " ".join(row["case"] + ": " + row["why"] for row in cases
                                if row.get("kind") in CONFIRMATION_KINDS or row.get("needs_author_confirmation"))
            questions.append(("statement", entry["view"], entry["issue"], boundary, entry["next"]))
        proof = entry.get("proof_alignment")
        if proof and proof["route"] == "unresolved" and proof["actor"] == "Author":
            questions.append(("proof", proof, proof["summary"], proof["paper_refs"], proof["next"]))
        for kind, source, question, case, choices in questions:
            decision = source.get("author_decision", {})
            key = ("shared", decision["key"]) if decision else (kind, cid)
            question = decision.get("question", question)
            group = groups.setdefault(key, dict(question=question, claims=[], items=[], dependents=[]))
            if cid not in group["claims"]:
                group["claims"].append(cid)
            group["items"].append(dict(claim=cid, kind=kind, question=question, case=decision.get("case", case),
                                       choices=decision.get("choices", choices),
                                       review_url=review_url(cid)))
            for dep in affected.get(cid, []):
                if dep not in group["dependents"]:
                    group["dependents"].append(dep)
    return list(groups.values())


def _audit_package(work):
    if work.get("status") in ("closed", "conditional") and work.get("closure"):
        return work["closure"]["package"]
    return (work.get("statement_check") or work["closure"])["package"]


def exact_sources(root, work, audit):
    from atlas import local
    result = []
    if not audit:
        return result
    package = _audit_package(work)
    seen = set()
    for c in sorted(audit.get("statement", {}).get("constants", []),
                    key=lambda x:(x["name"] != audit["expected"], x["name"])):
        lines = c.get("lines")
        if not lines or (c["file"],tuple(lines)) in seen:
            continue
        seen.add((c["file"],tuple(lines)))
        source = local(root, package + "/" + c["file"]).read_text(encoding="utf-8-sig").splitlines()
        item = dict(name=c["name"], file=c["file"], lines=lines,
                    text="\n".join(source[lines[0]-1:lines[1]]))
        if c.get("noncomputable"):
            item["noncomputable"] = True
        if c.get("pp_no_notation"):
            item["pp_no_notation"] = c["pp_no_notation"]
        result.append(item)
    return result


def witness_source(root, work, audit):
    from atlas import local
    hyp = (audit or {}).get("hypotheses")
    if not hyp:
        return None
    item = dict(declaration=hyp["declaration"], proposition=hyp["proposition"])
    file, lines = hyp.get("file"), hyp.get("lines")
    if file and lines:
        package = _audit_package(work)
        source = local(root, package + "/" + file).read_text(encoding="utf-8-sig").splitlines()
        item.update(file=file, lines=lines, text="\n".join(source[lines[0]-1:lines[1]]))
    return item


def get_packet(root, cid):
    from atlas import (
        _is_undistilled, claim_basis, current_statement_audit, evaluate_step_verification,
        extract_proof_metrics, load_bound_tex_sources, local, manuscript_claims,
        proof_work_profile, read_source, resolve_claim_step_map, resolve_detached_proof, supplement_anchor,
    )
    project = read(root/"project.json", {})
    read_source(root,project["pdf"])
    claim = next((c for c in manuscript_claims(root,project) if c["id"]==cid), None)
    if claim is None:
        raise ValueError("Unknown claim")
    work = project.get("work", {}).get(cid, {})
    reader = read(local(root,project["reader"]), {}) if project.get("reader") else {}
    note = reader.get("claims", {}).get(cid, {})
    basis = claim_basis(cid, note, work)
    audit = None
    checked = False
    conditional = False
    statement_checked = False
    assumes = []
    if work.get("status") in ("closed", "conditional") or work.get("statement_check"):
        try:
            audit, checked = current_statement_audit(root,cid,work)
            statement_checked = True
            if work.get("status") == "conditional":
                conditional = True
                assumes = list((audit or {}).get("assumes") or [])
        except (ValueError, OSError):
            pass
    comp = read(root/"comparisons.json", {}).get(cid)
    profile = proof_work_profile(project)
    undistilled = _is_undistilled(cid, work, profile, checked, conditional)
    distilled = work.get("distilled") if isinstance(work.get("distilled"), bool) else None
    metrics = extract_proof_metrics(audit)
    tex_sources = load_bound_tex_sources(root, project)
    default_main = ((work.get("assembly") or {}).get("declaration")
                    or (work.get("closure") or {}).get("declaration")
                    or (audit or {}).get("declaration"))
    step_map = resolve_claim_step_map(root, cid, work, note, tex_sources, default_main=default_main)
    step_verif = evaluate_step_verification(
        cid, step_map, audit, proof_checked=(checked or conditional), changed=False,
    )
    has_supp_entry = basis == "supplied" or bool(step_verif and step_verif.get("supplied_steps", 0) > 0)
    supp_url = f"supplement.md#{supplement_anchor(cid)}" if has_supp_entry else ""
    detached = resolve_detached_proof(root, note)
    data = packet(root,project,claim,work,audit,comp,history(root,cid),checked,statement_checked,
                  conditional=conditional,assumes=assumes,basis=basis,proof_metrics=metrics,
                  distilled=distilled,undistilled=undistilled,supplement_url=supp_url,
                  step_verification=step_verif, detached_proof=detached)
    data["paper_source"] = {"file": claim["file"], "line": claim["line"]}
    data["detached_proof"] = {k: v for k, v in zip(("location", "excerpt"), detached) if v}
    if data["proof_binding"]:
        data["proof_declaration"] = audit["declaration"]
        data["proof_files"] = sorted(name for name in work["checked_inputs"] if name.endswith(".lean"))
    data["page"] = work.get("page") or note.get("page")
    data["sources"] = exact_sources(root,work,audit)
    data["witness"] = witness_source(root,work,audit)
    return data


@contextmanager
def project_lock(root):
    path = Path(tempfile.gettempdir()) / ("proof-atlas-" + digest(str(root.resolve())) + ".lock")
    with path.open("a+b") as lock:
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def decide(root,cid,token,decision,by,comment="",paper_edit="",scope_note=""):
    from atlas import atomic
    if decision not in ("approve","difference","skip","accept_statement","retry_proof"):
        raise ValueError("Unknown decision")
    with project_lock(root):
        data = get_packet(root,cid)
        if token != data["token"]:
            raise ValueError("The evidence or review changed. Reload and review the current version.")
        if decision == "skip":
            return
        if not by.strip() or (decision=="difference" and not comment.strip()):
            raise ValueError("Enter your name and describe any difference.")
        if decision in ("accept_statement", "retry_proof") and not (data["ready"] and data["verification"].get("strategy_badge")):
            raise ValueError("This action requires a current matching statement with a divergent proof")
        if decision=="approve" and not data["ready"]:
            raise ValueError("Approval requires a current checked comparison with no outstanding difference.")
        event = dict(by=by.strip(), decision=decision, comment=comment.strip(), version=data["version"],
                     at=datetime.now(timezone.utc).isoformat(), view=data["view"], sources=data["sources"])
        if decision in ("accept_statement", "retry_proof"):
            event.update(strategy_key=data["strategy_key"], proof_binding=data["proof_binding"], strategy_diff=data["verification"]["strategy_diff"])
            if decision == "retry_proof":
                event["next"] = RETRY_PROOF
        if data["defaults"]:
            event["defaults"] = data["defaults"]
        if paper_edit.strip():
            event["paper_edit"] = paper_edit.strip()
        if scope_note.strip():
            event["scope_note"] = scope_note.strip()
        if data["stronger_result"]:
            event["stronger_result_seen"] = data["stronger_result"]
        event["id"] = digest(event)
        path = root/"reviews.json"
        book = read(path, {"version":1,"claims":{}})
        book["claims"].setdefault(cid,[]).append(event)
        atomic(path, (json.dumps(book,indent=2,ensure_ascii=False)+"\n").encode())


def save_comparison(root,cid,record):
    """Install the agent's two readings only against the evidence it actually read."""
    from atlas import atomic
    with project_lock(root):
        data = get_packet(root,cid)
        if not data["statement_checked"] or not data["view"]["bindings"]["statement"]:
            raise ValueError("Refresh the checked statement fingerprint before recording a comparison")
        if record.get("bindings") != data["view"]["bindings"]:
            raise ValueError("Comparison inputs changed; repeat the readings")
        required = ("paper_reading","lean_reading","paper_refs","lean_refs")
        if any(not isinstance(record.get(k),str) or not record[k].strip() for k in required):
            raise ValueError("Supply both independent mathematical readings and their source references")
        result = record.get("result")
        if result not in ("match","difference","unsure"):
            raise ValueError("Choose match, difference or unsure")
        validate_analysis(record.get("analysis"), result, require_kinds=True)
        if "needs_author_confirmation" in record:
            if type(record["needs_author_confirmation"]) is not bool:
                raise ValueError("needs_author_confirmation must be a boolean")
            if record["needs_author_confirmation"] and not any(
                row.get("kind") in CONFIRMATION_KINDS for row in record["analysis"]["cases"]
            ):
                raise ValueError(
                    "needs_author_confirmation requires at least one chosen reading, added hypothesis, or restriction case"
                )
        if "proof_alignment" in record:
            validate_proof_alignment(record["proof_alignment"], data["proof_binding"])
            if (data["require_faithfulness_audit"] and record["proof_alignment"]["route"] == "different route"
                    and not record["proof_alignment"].get("strategy_diff")):
                raise ValueError("Supply a concise strategy_diff for the different proof route")
        if "author_decision" in record:
            validate_author_decision(record["author_decision"])
        assessments = record["analysis"].get("default_assessments", {})
        expected_ids = {finding["id"] for finding in data["defaults"]}
        if not isinstance(assessments, dict) or set(assessments) != expected_ids:
            raise ValueError("Supply one assessment for each current default-value finding, keyed by its id")
        for finding_id, assessment in assessments.items():
            if (not isinstance(assessment, dict) or assessment.get("status") not in ("justified", "needs attention")
                    or not isinstance(assessment.get("explanation"), str) or not assessment["explanation"].strip()):
                raise ValueError(f"{finding_id}: give a status (justified or needs attention) and a short explanation")
        if "stronger_result" in record and (result!="match" or
                not isinstance(record["stronger_result"],str) or not record["stronger_result"].strip()):
            raise ValueError("Use a stronger-result note only for a match and describe the extra conclusion")
        if result != "match" and (record.get("actor") not in ("Proof agent","Author") or
                                  not all(isinstance(record.get(k),str) and record[k].strip() for k in ("issue","next"))):
            raise ValueError("Record the precise issue, next actor and action")
        path=root/"comparisons.json"
        comparisons=read(path,{})
        prior=comparisons.get(cid,{})
        if prior.get("result") in ("difference","unsure") and result=="match" and not record.get("resolution"):
            raise ValueError("Record how the prior discrepancy was resolved")
        ids={e["id"] for e in data["events"] if e["decision"]=="difference"}
        resolves=record.get("resolves",[])
        if not isinstance(resolves,list) or any(i not in ids for i in resolves) or (resolves and not record.get("resolution")):
            raise ValueError("Reference reported feedback IDs and explain the resolution")
        # Repeating a statement comparison alone need not discard a current proof comparison.
        if "proof_alignment" not in record and data.get("proof_alignment"):
            record = dict(record, proof_alignment=data["proof_alignment"])
        # Completion belongs to a specific request and survives later proof/comparison edits.
        record = dict(record)
        record.pop("completed_retry_id", None)
        request = latest_retry(data["events"])
        if request and (retry_completed(request, prior) or retry_completed(request, record)):
            record["completed_retry_id"] = request["id"]
        comparisons[cid]=record
        atomic(path,(json.dumps(comparisons,ensure_ascii=False,indent=2)+"\n").encode())


def terminal(root,labels,by,ask=input):
    import sys
    from atlas import manuscript_claims
    if not sys.stdin.isatty() or not by.strip():
        raise ValueError("Review in an interactive terminal with --by NAME")
    project = read(root/"project.json", {})
    for cid in labels or [c["id"] for c in manuscript_claims(root,project)]:
        data=get_packet(root,cid)
        if not labels and (data["approved"] or data.get("preapproved") or not data["statement_checked"]) and data["verification"].get("proof_alignment") != "diverges":
            continue
        print(cid, data["view"]["edition"], data["view"]["excerpt"], sep="\n")
        if negation := data.get("refutation"):
            print("Formal statement refuted in Lean",
                  f'{negation["declaration"]} proves ¬ {negation["expected"]}',
                  negation["case"], sep="\n")
        if data["stronger_result"]:
            print("Lean proves more",data["stronger_result"],sep="\n")
        if data["author_scope"]:
            print("Author's scope note",data["author_scope"],sep="\n")
        view=data["view"]
        assessments = view.get("analysis", {}).get("default_assessments", {})
        for finding in data["defaults"]:
            assessment = assessments.get(finding["id"], {})
            print(f'{finding["constant"]} · {finding["construct"]} · {assessment.get("status", "not assessed")}',
                  assessment.get("explanation", ""), sep="\n")
        if analysis := view.get("analysis"):
            print("Agent analysis", analysis["summary"], sep="\n")
            for row in analysis["cases"]:
                print(row["case"]+" · "+row.get("kind", "not classified"), "Paper: "+row["paper"], "Lean: "+row["lean"],
                      row["why"], sep="\n")
            print("Scope", analysis["scope"], sep="\n")
            if not data["feedback_open"]:
                if data.get("refutation") and view["result"] == "match":
                    print(REFUTED_ADVICE_TITLE, REFUTED_ADVICE, sep="\n")
                else:
                    print(ADVICE[view["result"]], analysis["advice"], sep="\n")
                    if analysis.get("suggested_feedback"):
                        print("Suggested feedback", analysis["suggested_feedback"], sep="\n")
        if proof := data["proof_alignment"]:
            print("How the proofs compare", proof["route"], proof["summary"], proof["paper_refs"], proof["lean_refs"], sep="\n")
            for step in proof["steps"]:
                print("Paper: " + step["paper"], "Lean: " + step["lean"], step["finding"], sep="\n")
            if proof["route"] == "unresolved":
                print(proof["actor"], proof["next"])
        elif data["proof_binding"]:
            print("Proof argument comparison pending.")
        for key in ("paper_reading","paper_refs","lean_reading","lean_refs"):
            print(data["view"][key])
        for source in data["sources"]:
            print(source["file"],source["lines"],source["text"],sep="\n")
        print(data["assessment"],data["issue"],data["actor"],data["next"],sep="\n")
        for event in data["events"]:
            print(event["at"],event["by"],event["decision"],event["comment"])
        options = f"Type {cid} to approve, " if data["ready"] else ""
        if data["verification"].get("strategy_badge"):
            print(data["verification"]["strategy_badge"], data["verification"]["strategy_note"], sep="\n")
            for name, value in data["verification"]["strategy_diff"].items():
                print(name.replace("_", " ").capitalize(), value)
            options += "A to accept as statement-verified, R to retry with the manuscript's proof, "
        answer=ask(options+"! to report a difference, or Enter to skip: ").strip()
        if answer=="!":
            decide(root,cid,data["token"],"difference",by,ask("What differs? "))
        elif answer in ("A", "R") and data["verification"].get("strategy_badge"):
            decide(root,cid,data["token"],"accept_statement" if answer=="A" else "retry_proof",by)
        elif answer==cid and data["ready"]:
            decide(root,cid,data["token"],"approve",by,scope_note=ask("Optional scope note for this approval (Enter to omit): "))
