"""Reference adapter. Receives public inputs on stdin, emits candidates only."""
import json
from pathlib import Path
import subprocess
import sys


def compare(reading, candidate):
    # Fail closed on invalid Lean inputs. A different normal form is only
    # a classifier prediction, not a proof of mathematical inequivalence.
    source = f"import Std\nexample : ({reading} : Prop) = ({candidate}) := by rfl\n"
    proc = subprocess.run(["lean", "--stdin"], input=source, text=True, capture_output=True)
    if proc.returncode and "rfl" not in proc.stdout:
        return None
    return proc.returncode == 0


def generate(root, job):
    from alignment import parse_reading, risks
    from draft_lean import Session
    from proof_search import sweep

    result, targets = {}, {}
    track, mode = job["track"], job["mode"]
    for claim in job["claims"]:
        name = claim["id"]
        row = result[name] = {}
        if track == "correspondence" and mode == "flags":
            row["matches"] = not risks(claim["manuscript"], claim["candidate"])
            continue
        if track == "proof":
            targets[name] = claim["statement"]
            continue
        try:
            reading = parse_reading(claim["manuscript"])
        except ValueError:
            continue
        if track == "correspondence":
            row["matches"] = compare(reading, claim["candidate"])
        else:
            row["statement"] = reading
            if track == "paper":
                targets[name] = reading

    if targets:
        (root/"lean-toolchain").write_text(job["pin"])
        (root/"lakefile.toml").write_text('name = "Generation"\n')
        subprocess.run(["lake", "update"], check=True, stdout=sys.stderr)
        session = Session(root, "Study")
        try:
            pairs = list(targets.items())
            for i in range(0, len(pairs), 64):
                group = pairs[i:i+64]
                headers = [f"theorem trial_{name} : {prop}" for name, prop in group]
                if mode == "grind":
                    # The unmodified Lean tactic is the entire strategy.
                    for (name, _), header in zip(group, headers):
                        reply = session.check("import Std\n" + header + " := by grind\n")
                        if not any(d.get("severity") == 1 for d in reply["diagnostics"]):
                            result[name]["proof"] = ["grind"]
                else:
                    reports = sweep(session, headers, starts=["intros"] * len(group),
                                    enhanced=mode != "basic")
                    for (name, _), report in zip(group, reports):
                        result[name]["proof"] = report["proof"]
        finally:
            session.close()
    return dict(claims=result, usage=dict(llm_calls=0, input_tokens=0,
                output_tokens=0, model_cost_usd=0, human_interventions=0))


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()/"scripts"))
    print(json.dumps(generate(Path.cwd(), json.load(sys.stdin)), ensure_ascii=False))
