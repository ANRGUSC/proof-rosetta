"""Independent paper-only translation comparison. No score treats reference choice as author intent."""
from collections import Counter
import json
from pathlib import Path
import time
import corpus
from evaluate import HERE, certify, compare, generate, parse, digest


from correspondence.transport import adapt
from correspondence.kernel import try_domain


def run(transport=False, hard=False):
    data = corpus.hard() if hard else corpus.prospective()
    raw = (HERE/("third-independent.json" if hard else "independent.json")).read_bytes()
    translations = json.loads(raw)
    assert len(translations) == len(data)
    t0 = time.perf_counter()
    rows, jobs, failures, batches = [], [], {}, []
    restricted = []
    for i, (example, pred) in enumerate(zip(data,translations)):
        ref = example["reference"]
        cand = pred["formalization"]
        row = dict(id=i, topic=example["family"], interpretation=pred["ambiguity"])
        rows.append(row)
        try:
            if cand is None:
                raise ValueError("no candidate")
            a = parse(ref)
            b, bridge = adapt(a,cand) if transport else (parse(cand),None)
            row["transport"] = bridge
            d = compare(a,b,smt=True)
            row.update(status=d["status"], examples=d["counterexamples"],
                       reordered=set(a.names)==set(b.names) and a.names!=b.names)
            for key in ("natural_extension","negative_input"):
                if key in d:
                    row[key] = d[key]
            src, names = generate(i,a,b,d)
            for side, raw_statement in (("paper",ref), ("candidate",cand)):
                label = f"{side}Original{i}"
                if side == "candidate" and bridge:
                    src += (f"theorem {label} : ({b.lean()}) ↔ ({cand}) := {bridge}\n"
                            f"#print axioms {label}\n")
                    names.append(label)
                    continue
                src += (f"theorem {label} : close RCase{i}.{side} = ({raw_statement}) := rfl\n"
                        f"#print axioms {label}\n")
                names.append(label)
            jobs.append((i,src,names))
            if try_domain(d):
                body, decls = generate(i,a,b,d,domain=True)
                restricted.append((i,body,decls))
        except ValueError as e:
            row.update(status="unsupported", explanation=str(e))
    certify(jobs, batches, failures)
    secondary, rejected = [], {}
    certify(restricted,secondary,rejected)
    for row in rows:
        if row["status"] == "unsupported" or str(row["id"]) in failures:
            row["result"] = "unresolved"
        else:
            row["result"] = "separated" if row["status"] == "different" else "aligned"
        if row["result"] == "separated" and any(row["id"] in b["ids"] for b in secondary):
            row["agrees_on_domain"] = True
    return dict(supplemental=secondary, domain_failures=rejected, input_sha256=digest(raw), pairs=rows, counts=Counter(r["result"] for r in rows),
                failures=failures,batches=batches,seconds=time.perf_counter()-t0,
                reader_usage=None, comparison_llm_calls=0)


if __name__ == "__main__":
    import sys
    print(json.dumps(run("--transport" in sys.argv, "--hard" in sys.argv),ensure_ascii=False,indent=2))
