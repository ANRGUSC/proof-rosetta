"""Source binding, automatic preflight and postflight, and append-only correspondence evidence."""
from datetime import datetime, timezone
import json
import re
import subprocess

import author_review as review
from alignment import risks, verbalize
from audit_lean import strip_lean_comments_and_strings
from . import kernel, readers, context
from .compare import compare
from .language import from_english, from_tex, parse
from .repair import converge
from .transport import adapt


def directory(root, cid):
    from atlas import local
    return local(root, "correspondence/"+review.digest(cid))


def body(claim):
    raw = claim["excerpt"].strip()
    k = re.escape(claim["kind"])
    m = re.match(r"\\begin\{"+k+r"\}(?:\s*\[[^]]*\])?\s*(?:\\label\{[^{}]*\})?(.*?)\\end\{"+k+r"\}",
                 raw, re.S)
    return (m[1] if m else raw).strip()


def translate(text):
    """Only a full parse can supply a primary contract. Never mine a convenient substring."""
    if text.startswith(("$", r"\[")):
        return from_tex(text)
    return from_english(text)


def read_candidate(sources, audit):
    expected = (audit or {}).get("expected", "")
    obj = next((s for s in sources if s["name"] == expected), {})
    text = strip_lean_comments_and_strings(obj.get("text", ""))
    m = re.fullmatch(r"\s*(?:noncomputable\s+)?(?:def|abbrev)\s+([\w.']+)\s*:\s*Prop\s*:=\s*(.+?)\s*",
                     text, re.S)
    if m and m[1].split(".")[-1] == expected.split(".")[-1]:
        return m[2]
    return obj.get("pp_no_notation", "").partition(":=")[2].strip()


def inputs(root, project, claim, work, audit, sources):
    from atlas import local
    deps = review.read(local(root, project["reader"]), {}).get("dependencies", []) if project.get("reader") else []
    binding = dict(**review.bindings(project, claim, audit), definitions=review.digest(sources),
                   dependencies=review.digest(deps), defaults=review.digest((audit or {}).get("defaults", [])))
    return binding, deps


def make_packets(root, project, claim, audit, sources):
    from atlas import read_source
    # Bind the full manuscript for context. Do not leak reader notes, target names or proof receipts.
    texts = {s["path"]: read_source(root, s).decode("utf-8-sig") for s in project["tex"]}
    paper = dict(file=claim["file"], line=claim["line"], statement=body(claim), manuscript=texts)
    lean = dict(expected=audit["expected"], constants=[
        dict(name=s["name"], definition=strip_lean_comments_and_strings(s["text"]),
             elaborated=s.get("pp_no_notation", "")) for s in sources],
        defaults=audit.get("defaults", []))
    return readers.packets(paper, lean)


def histories(root, cid):
    path = directory(root, cid)
    return [review.read(f, {}) for f in sorted(path.glob("*.json")) if f.is_file()]


def persist(root, cid, event):
    from atlas import atomic
    folder = directory(root, cid)
    folder.mkdir(exist_ok=True, parents=True)
    key = review.digest(event)
    if any(f.name.endswith(key+".json") for f in folder.glob("*.json")):
        return
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    atomic(folder/(now+"-"+key+".json"), (json.dumps(event, ensure_ascii=False, indent=2)+"\n").encode())


def proposed(claim, attempts):
    try:
        return translate(body(claim)), "controlled manuscript"
    except ValueError:
        pass
    # A source-only alternative is a hypothesis. No agreement can promote it to primary text.
    if attempts and attempts.get("paper", {}).get("formalization"):
        try:
            return parse(attempts["paper"]["formalization"]), "independent interpretation"
        except ValueError:
            pass
    return None, "unrestricted manuscript"


def bound_kernel(saved, sources, audit, binding, left, right, transport):
    """Reconstruct a receipt before display. This does not execute or independently verify it."""
    try:
        k = saved["kernel"]
        snippet, names = kernel.generate(0, left, right, saved, audit["expected"], transport,
                                         controlled=True, domain="RCase0.restrictedBridge" in k["axioms"])
        file = next(s["file"] for s in sources if s["name"] == audit["expected"])
        program = kernel.header([file[:-5].replace("/", ".")], controlled=True)+snippet
        relation = "separated" if any(".drift" in n for n in names) else "aligned"
        if (k.get("sha256") == kernel.program_digest(program) and k.get("program") == program
                and k.get("relation") == relation and k.get("toolchain") == binding["toolchain"]
                and set(k.get("axioms",{})) == {"RosettaContract.sound", *names}):
            return k
    except (KeyError, StopIteration, TypeError, ValueError, AttributeError):
        return None
    return None


def assess(root, project, claim, work, audit, *, sources=None, smt=False, command=None,
           check=False, save=False, phase="inspection"):
    cid = claim["id"]
    if sources is None:
        sources = review.exact_sources(root, work, audit) if audit else []
    binding, deps = inputs(root, project, claim, work, audit, sources)
    from .cme import reading
    item = reading(claim, work)
    if item and item["origin"] == "translation":
        binding["cme"] = review.digest(item)
    prior = histories(root, cid)
    current = [e for e in prior if e.get("binding") == binding]
    evidence = next((e for e in reversed(current) if e.get("readers")), {})
    attempts = evidence.get("readers", {})
    if command and audit:
        attempts = readers.assess(command, make_packets(root, project, claim, audit, sources))
    left, origin = proposed(claim, attempts)
    if item and item["profile"] == "arithmetic" and item["origin"] == "translation":
        left, origin = from_english(item["text"]), "proposed translation"
    hint = read_candidate(sources, audit)
    result = dict(claim=cid, phase=phase, origin=origin, binding=binding,
                  status="unresolved", warnings=risks(body(claim), hint, (audit or {}).get("defaults")),
                  dependencies=[d["prerequisite"] for d in deps if d["claim"] == cid],
                  reachable=[s["name"] for s in sources], defaults=(audit or {}).get("defaults", []),
                  readers=attempts, matrix=readers.matrix(attempts) if attempts else [],
                  uncertainty=["The intended meaning of prose, surrounding conventions and edition selection remain external."])
    if item:
        result["cme"] = item
    elif work.get("cme_limit"):
        result["cme_limit"] = str(work["cme_limit"])
    tree = ((audit or {}).get("statement") or {}).get("scope_tree")
    if tree:
        result["scope_tree"] = tree
        result["scope_reading"] = describe(tree)
    result["context"] = context.collect(root, project, claim, body(claim))
    if result["context"]["missing_or_ambiguous"]:
        result["warnings"].append("Unresolved or duplicate source references")
    if cid in result["dependencies"] or cid in result["context"]["explicit"]:
        result["warnings"].append("Check self-reference for circular reasoning")
    if left:
        result.update(reference=left.lean(), source_reading=left.english())
    transport = None
    try:
        if left and work.get("transport_coordinates") is True:
            right, transport = adapt(left, hint)
            if transport:
                result["transport"] = transport
                result["uncertainty"].append("Explicit coordinate transport changes the representation. Check the intended roles.")
        else:
            right = parse(hint)
    except ValueError:
        right = None
        result["uncertainty"].append("No supported audited proposition. Check the declaration and definitions.")
        if hint:
            result["outline"] = verbalize(hint)
    if right:
        result.update(candidate=right.lean(), reading=right.english())
    if not left:
        result["uncertainty"].append("No full controlled reading of the manuscript.")
    if right and not left:
        from .compare import risks as term_risks
        result["concerns"] = {"lean": term_risks(right)}
    if right and attempts:
        result["alternative_checks"] = {}
        for role in ("paper", "lean", "alternative"):
            raw = attempts.get(role, {}).get("formalization")
            if not raw:
                continue
            try:
                independent = parse(raw)
                finding = compare(independent, right, smt=smt)
                if check and independent != left:
                    evidence = certify(root, work, audit, sources, independent, right, finding, transport)
                    if "kernel" in evidence:
                        finding["kernel"] = evidence["kernel"]
                    else:
                        finding["kernel_error"] = evidence.get("kernel_error")
                elif (not check and evidence.get("audit_sha256") == review.digest(audit)
                      and evidence.get("transport") == transport):
                    old = evidence.get("alternative_checks", {}).get(role, {})
                    k = bound_kernel(old, sources, audit, binding, independent, right, transport)
                    if k:
                        finding.update(kernel=k, counterexamples=old["counterexamples"])
                        if k["relation"] == "separated":
                            finding["status"] = "different"
                result["alternative_checks"][role] = finding
            except ValueError as e:
                result["alternative_checks"][role] = {"unresolved": str(e)}
    if left and right:
        d = compare(left, right, smt=smt)
        result.update(d)
        if (d["status"] == "different" and origin == "controlled manuscript" and not transport
                and not (set(left.names) == set(right.names) and left.names != right.names)):
            fixed, history = converge(left, right, smt=smt)
            result["revisions"] = history
            if fixed:
                result["proposal"] = fixed.lean()
        if check:
            result.update(certify(root, work, audit, sources, left, right, d, transport))
        else:
            # A display can quote a bound local receipt, never create one from matching strings.
            saved = next((e for e in reversed(current) if e.get("kernel") and e.get("transport") == transport and
                          e.get("reference") == left.lean() and e.get("candidate") == right.lean()
                          and e.get("audit_sha256") == review.digest(audit)), None)
            if saved:
                k = bound_kernel(saved, sources, audit, binding, left, right, transport)
                if k:
                    result.update(kernel=k, replay_phase=saved["phase"],
                                  counterexamples=saved["counterexamples"])
                else:
                    result["uncertainty"].append("Stored replay is stale or inconsistent.")
        if result.get("kernel"):
            result["status"] = result["kernel"]["relation"]
            if "RCase0.negativeInput" in result["kernel"]["axioms"]:
                result["uncertainty"].append("A checked signed assignment is admissible but lies outside the naturals.")
            if "RCase0.restrictedBridge" in result["kernel"]["axioms"]:
                result["agrees_on_domain"] = True
                result["domain_policy"] = work.get("correspondence_domain") == "admissible"
                result.pop("proposal", None)
                result["uncertainty"].append(
                    "The signed and natural presentations agree on their domain via the nonnegative embedding."
                    if "natural_extension" in d else
                    "Both contracts agree for every admissible assignment. Only the extension beyond that domain differs.")
            if "RCase0.paperText" in result["kernel"]["axioms"]:
                result["text_witness"] = ("exact" if origin == "controlled manuscript"
                                          and body(claim) == left.english() else "canonical")
    if audit and not result.get("alternative_checks") and attempts:
        result["uncertainty"].append("Independent prose assessments are advisory and have no arithmetic bridge.")
    if result.get("kernel") and result["status"] == "aligned":
        result["uncertainty"].append("Aligned predicates can conceal changed mathematical objects when both predicates are constant.")
    # An extensional certificate is always about explicit contracts. Reserve the narrower
    # automatic route for structured, grounded texts with actual domain evidence.
    result["controlled_match"] = bool(
        origin == "controlled manuscript" and result.get("kernel") and result["status"] == "aligned"
        and d["status"] in ("identical", "normalized") and len(d["feasible"]) == 2
        and not any(d["concerns"].values()) and not result["context"]["missing_or_ambiguous"]
        and not result.get("transport") and not result.get("defaults")
        and not any(a.get("status") == "different" for a in result.get("alternative_checks", {}).values()))
    result["audit_sha256"] = review.digest(audit)
    if save:
        persist(root, cid, result)
    result["history"] = [dict(phase=e.get("phase"), status=e.get("status"),
                              statement=e.get("binding", {}).get("statement"), current=e in current,
                              candidate=e.get("candidate"), proposal=e.get("proposal")) for e in prior]
    return result


def certify(root, work, audit, sources, left, right, comparison, transport=None):
    from atlas import local
    package = local(root, review._audit_package(work))
    record = next(s for s in sources if s["name"] == audit["expected"])
    file = record["file"]
    if file not in audit["checked_inputs"] or not file.endswith(".lean"):
        raise ValueError("missing audited statement module")
    if (package/"lean-toolchain").read_text(encoding="utf-8-sig").strip() != audit["toolchain"]:
        raise ValueError("toolchain mismatch")
    # A failed auxiliary proof never erases a checked separation.
    for extra in ([True, False] if kernel.try_domain(comparison) else [False]):
        try:
            snippet, names = kernel.generate(0, left, right, comparison, audit["expected"], transport,
                                             controlled=True, domain=extra)
            program = kernel.header([file[:-5].replace("/", ".")], controlled=True)+snippet
            receipt = kernel.replay(program, names, package=package)
            break
        except (ValueError, subprocess.TimeoutExpired) as err:
            if not extra:
                return dict(status="unresolved", kernel_error=str(err))
    receipt.update(relation="separated" if comparison["status"] == "different" else "aligned",
                   program=program, toolchain=audit["toolchain"])
    return dict(kernel=receipt)


def domain_authorized(result):
    """Only an explicitly selected domain and a checked bridge can satisfy this route."""
    return bool(result.get("domain_policy") and result.get("agrees_on_domain")
                and result.get("origin") == "controlled manuscript"
                and result.get("status") == "separated"
                and "RCase0.restrictedBridge" in result.get("kernel", {}).get("axioms", {}))


def disputed(result):
    return result["status"] in ("different", "separated") and not domain_authorized(result)


def enforce(result):
    """Drafting outside the fragment stays possible. Unresolved prose never earns a certificate."""
    if domain_authorized(result):
        return
    if (result["status"] == "separated" or
            (result["origin"] == "controlled manuscript" and result["status"] != "aligned")):
        raise ValueError(f"{result['claim']}: correspondence {result['status']}. "
                         "Inspect the correspondence evidence before proceeding.")


def audit_project(root, *, ids=(), **options):
    from atlas import current_statement_audit, manuscript_claims
    p = review.read(root/"project.json", {})
    claims = {c["id"]: c for c in manuscript_claims(root, p)}
    out = {}
    for cid in ids or claims:
        w = p.get("work", {}).get(cid, {})
        r = None
        if w.get("statement_check") or w.get("status") in ("closed", "conditional"):
            r = current_statement_audit(root, cid, w)[0]
        out[cid] = assess(root, p, claims[cid], w, r, **options)
    return out


def describe(t, depth=0):
    """Read the checked tree. Pretty-printed atom labels refer to original kernel terms."""
    space = "  " * depth
    if t[0] == "term":
        return space + t[2]
    if t[0] in ("For every", "Assume", "There exists", "Define"):
        text = t[0]+" "+t[1]+" : "+t[2][2]
        if t[0] == "Define":
            text += " := "+t[3][2]
        return space + text + "\n" + describe(t[-1], depth+1)
    return space + t[0] + "\n" + "\n".join(describe(child, depth+1) for child in t[1:])


def dashboard(entries, esc, url):
    rows = []
    for e in entries:
        d = e["correspondence_evidence"]
        badge = {"aligned": "Kernel alignment", "separated": "Kernel discrepancy",
                 "different": "Discrepancy lead", "identical": "Same structure",
                 "normalized": "Normalized match"}.get(d["status"], "Open interpretation")
        rows.append(f'<li><a href="{esc(url(e["id"]))}?view=lean">{esc(e["title"])}</a>'
                    f'<p>{badge} · {esc(d["origin"])} · {len(d.get("counterexamples", []))} separating assignments'
                    f' · {len(d["history"])} saved assessments</p></li>')
    return ('<section id="correspondence"><h2>Statement correspondence</h2>'
            '<p>Kernel alignment compares explicit contracts. Manuscript interpretation and author '
            'approval remain separate. Open a claim to inspect its evidence.</p><ol>' +
            "".join(rows) + '</ol></section>')
