"""Trusted proof-only example adapter. Optional artifact-0 is a pinned premise index."""
import json
from pathlib import Path
import re
import subprocess
import sys


def introduce(prop):
    """Name leading explicit binder groups from the frozen Std fragment convention."""
    names = []
    rest = prop.strip().removeprefix("∀").lstrip()
    while rest.startswith("("):
        end, depth = 0, 0
        for end, c in enumerate(rest):
            depth += (c == "(") - (c == ")")
            if not depth:
                break
        head, sep, _ = rest[1:end].partition(":")
        if depth or not sep or not re.fullmatch(r"[\w' ]+", head):
            return "intros"
        names.extend(head.split())
        rest = rest[end+1:].lstrip()
    return "intro " + " ".join(names) if names and rest.startswith(",") else "intros"


def generate(root, job):
    from draft_lean import Session
    from proof_search import refine, sweep

    if job["track"] != "proof":
        raise ValueError("Locked propositions only")
    (root/"lean-toolchain").write_text(job["pin"])
    (root/"lakefile.toml").write_text('name = "Generation"\n')
    subprocess.run(["lake", "update"], check=True, stdout=sys.stderr)
    session = Session(root, "Study")
    db = root/"artifact-0"
    answers = {}
    try:
        for offset in range(0, len(job["claims"]), 64):
            batch = job["claims"][offset:offset+64]
            headers = [f'theorem trial_{c["id"]} : {c["statement"]}' for c in batch]
            starts = [introduce(c["statement"]) for c in batch]
            rows = sweep(session, headers, starts=starts)
            todo = [i for i, r in enumerate(rows) if not r.get("proof")]
            if todo:
                extra = refine(session, [headers[i] for i in todo], starts=[starts[i] for i in todo],
                               index=db if db.is_file() else None)
                for i, row in zip(todo, extra):
                    rows[i] = row
            for claim, result in zip(batch, rows):
                answers[claim["id"]] = dict(proof=result.get("proof"))
    finally:
        session.close()
    return dict(claims=answers, usage=dict(llm_calls=0, input_tokens=0, output_tokens=0,
                                          model_cost_usd=0, human_interventions=0))


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()/"scripts"))
    print(json.dumps(generate(Path.cwd(), json.load(sys.stdin)), ensure_ascii=False))
