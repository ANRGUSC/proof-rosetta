"""Audit the published development pilot after its documented change of scheduling."""
import json
from pathlib import Path

from report import summarize
from run import digest, encode, jobs, read, report

EVIDENCE = Path(__file__).resolve().parent/"evidence"


def observed(folder, tracks):
    """Demand exactly the declared subset, failures included."""
    locked = read(folder/"manifest.json")["locked"]
    trials, expected = [], {"manifest.json"}
    for job in jobs(locked):
        if job["track"] in tracks:
            key = digest(encode(job))
            path = folder/(key+".json")
            expected.add(path.name)
            raw = read(path)
            if raw["job"] != key:
                raise ValueError("Mixed initial trial")
            trials.append((job, raw["result"]))
    if expected != {p.name for p in folder.glob("*.json")}:
        raise ValueError("Unexpected or missing observations")
    return summarize(dict(tracks={t:locked["suite"]["tracks"][t] for t in tracks}), trials)


def pilot(folder=EVIDENCE):
    initial = read(folder/"initial"/"manifest.json")["locked"]
    arms = initial["suite"]["tracks"]
    tracks = observed(folder/"initial", ["correspondence", "paper"])
    protocols = {"initial": digest(encode(initial))}
    for name, track in [("translation", "translation"), ("shared", "proof")]:
        locked = read(folder/name/"manifest.json")["locked"]
        protocols[name] = digest(encode(locked))
        if locked["corpus"] != initial["corpus"] or locked["suite"]["tracks"] != {track:arms[track]}:
            raise ValueError("Changed cohort or search arms")
        for key in ("pin", "verifier", "repeats", "seed", "cases", "threads"):
            if locked["suite"][key] != initial["suite"][key]:
                raise ValueError(f"Changed {key} between pilot launches")
        output = report(folder/name)
        if name == "translation":
            tracks.update(output["tracks"])
        else:
            result = output["result"]
            planned = list(jobs(locked))
            if result["status"] != "finished":
                assigned = {}
                for job in planned:
                    arm = assigned.setdefault(job["arm"]["id"], dict(assigned=0, verified=0))
                    arm["assigned"] += len(job["case"]["claims"])
                tracks["proof"] = dict(result, arms=assigned)
                continue
            if len(planned) != len(result["cells"]):
                raise ValueError("Missing generation cell")
            for cell, job in zip(result["cells"], planned):
                key = digest(encode(job))
                saved = read(folder/name/(key+".draft.json"))
                actual = saved["result"]
                if (saved["job"] != key or cell["paper"] != job["case"]["id"] or
                        cell["arm"] != job["arm"]["id"] or cell["repeat"] != job["repeat"]):
                    raise ValueError("Unmatched generation cell")
                if set(cell["rows"]) != {r["id"] for r in job["case"]["claims"]}:
                    raise ValueError("Missing assignment")
                for claim, row in cell["rows"].items():
                    if row["proposal"] != actual.get("proposals", {}).get(claim, {}):
                        raise ValueError("Changed proposal")
                    if row["ok"] and not (row["lock"] and row["proof_bytes"] and "axioms" in row):
                        raise ValueError("Missing proof evidence")
            tracks["proof"] = {k:v for k,v in result.items() if k != "cells"}
    return dict(protocols=protocols, tracks=tracks)


if __name__ == "__main__":
    print(json.dumps(pilot(), ensure_ascii=False, indent=2))
