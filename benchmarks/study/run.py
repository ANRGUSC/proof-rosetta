"""Pre-register, run/resume and summarize family-paired Proof Rosetta experiments."""
import argparse
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent))
from worker import safe
from report import summarize

TRACKS = {
    "proof": {"basic", "adaptive", "grind"},
    "translation": {"controlled"},
    "correspondence": {"flags", "defeq"},
    "paper": {"adaptive", "basic", "grind"},
}
ENGINE = ("adapter.py", "worker.py", "report.py", "run.py", "batch.py", "review.py")


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def store(path, data):
    """Publish a complete envelope without overwriting an earlier observation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(encode(dict(sha256=digest(encode(data)), data=data)) + b"\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.link(tmp.name, path)
    finally:
        os.unlink(tmp.name)


def read(path):
    envelope = json.loads(path.read_bytes())
    if digest(encode(envelope["data"])) != envelope["sha256"]:
        raise ValueError(f"Modified {path}")
    return envelope["data"]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def revision(ref):
    if not re.fullmatch(r"HEAD|[0-9a-f]{7,40}", ref):
        raise ValueError("Use HEAD or a Git commit hash")
    return git("rev-parse", "--verify", ref + "^{commit}").decode().strip()


@lru_cache(maxsize=10)
def files(ref):
    """Only pinned skill code. Never stage test examples, cached proofs, or benchmark outputs."""
    code = {}
    raw = git("archive", "--format=zip", ref, "build-proof-atlas/scripts")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for item in archive.namelist():
            p = Path(item)
            base = Path("build-proof-atlas/scripts")
            if p.parent in (base, base/"correspondence") and p.suffix in (".py", ".lean"):
                code[str(p.relative_to(base))] = archive.read(item)
    if not code:
        raise ValueError("No vendorable skill sources at " + ref)
    return code


def version(cmd):
    return subprocess.check_output([cmd, "--version"], text=True).strip()


def runtime():
    return dict(engine={k: digest((HERE/k).read_bytes()) for k in ENGINE},
                python=platform.python_version(), lean=version("lean"), lake=version("lake"))


def machine():
    return dict(platform=platform.platform(), logical_cpus=os.cpu_count(),
                affinity=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None)


def validate(suite, catalog, check_sources):
    if not 1 <= suite["repeats"] <= 100 or not 1 <= suite["threads"] <= 64 or not 1 <= suite["timeout_s"] <= 86400:
        raise ValueError("Invalid repetitions, thread count or timeout")
    if not suite["tracks"] or not suite["cases"] or not isinstance(suite["seed"], int):
        raise ValueError("Missing trial inventory, track or seed")
    if suite.get("shared_audit") and set(suite["tracks"]) != {"proof"}:
        raise ValueError("Shared audit supports only proof trials")
    ids = set()
    for case in suite["cases"]:
        key = case["id"]
        if key in ids or key not in catalog or catalog[key]["split"] != "dev":
            raise ValueError(f"Expected a unique development paper ID: {key}")
        ids.add(key)
        if "family" in case and case["family"] != catalog[key]["family"]:
            raise ValueError("Wrong paper family")
        if case["scope"] not in ("fragment", "paper") or not case.get("claims") or not case.get("source"):
            raise ValueError("Missing task inventory or provenance")
        if case["scope"] == "paper" and not (case.get("inventory_reviewer") and case.get("inventory_sha256")
                                              == digest(encode(case["claims"]))):
            raise ValueError("Whole-paper scope requires a reviewed complete inventory")
        seen = set()
        for claim in case["claims"]:
            k = claim["id"]
            if k in seen or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", k) or set(claim.get("deps", [])) - seen:
                raise ValueError("Duplicate, invalid or non-topological claim")
            if not safe(claim["reference"]) or not claim["manuscript"].strip():
                raise ValueError("Reference or manuscript missing or invalid")
            if "correspondence" in suite["tracks"] and (not safe(claim["candidate"]) or type(claim["matches"]) is not bool):
                raise ValueError("Correspondence requires a valid candidate and sealed boolean label")
            seen.add(k)
    for track, arms in suite["tracks"].items():
        if track not in TRACKS or not arms or len({a["id"] for a in arms}) != len(arms):
            raise ValueError("Expected a known track and unique arms")
        for arm in arms:
            if arm["mode"] not in TRACKS[track] | {"external"}:
                raise ValueError(f"Invalid {track} adapter")
            if arm["mode"] == "external" and not arm.get("adapter"):
                raise ValueError("External adapter required")
            if arm.get("artifacts") and arm["mode"] != "external":
                raise ValueError("Built-in generators cannot use training artifacts")
            for artifact in arm.get("artifacts", []):
                if not artifact["sources"]:
                    raise ValueError("Unattributed retrieval, model or training artifact")
                for target in ids:
                    check_sources(target, artifact["sources"])


def corpus(suite):
    if suite.get("corpus") == "pilot":
        from papers import DEV_PAIR_SHA256, load_pair

        def no_artifacts(*_):
            raise ValueError("The two-paper pilot admits no learned artifacts")
        return DEV_PAIR_SHA256, load_pair(), no_artifacts
    if suite.get("corpus") != "v1":
        raise ValueError("Choose pilot or v1")
    from papers import FREEZE_SHA256, load, validate_sources
    return FREEZE_SHA256, load(), validate_sources


def checked_inputs(suite, base):
    """Check provenance, coverage of aliases and bytes when freezing or resuming."""
    if suite["corpus"] != "v1":
        return
    from papers import checked_artifact
    for arms in suite["tracks"].values():
        for arm in arms:
            for artifact in arm.get("artifacts", []):
                record = artifact["provenance"]
                if record["papers"] != artifact["sources"]:
                    raise ValueError("Conflicting artifact provenance")
                path = (base/artifact["path"]).resolve(strict=True)
                for case in suite["cases"]:
                    blocked = []
                    for c in case["claims"]:
                        if not c.get("type_hashes") or not isinstance(c["type_hashes"], list):
                            raise ValueError("Audit every reference and equivalent before retrieval")
                        blocked.extend(c["type_hashes"])
                    checked_artifact(case["id"], blocked, path, record)
                artifact.update(path=str(path), sha256=record["sha256"])


def freeze(suite_path, target):
    suite = json.loads(suite_path.read_bytes())
    corpus_hash, catalog, validate_sources = corpus(suite)
    validate(suite, catalog, validate_sources)
    checked_inputs(suite, suite_path.parent)
    suite["verifier"] = revision(suite["verifier"])
    for arms in suite["tracks"].values():
        for arm in arms:
            arm["commit"] = revision(arm["commit"])
            if arm["mode"] == "external":
                arm["code"] = (suite_path.parent/arm["adapter"]).read_text()
                arm["adapter"] = Path(arm["adapter"]).name
    for case in suite["cases"]:
        case["family"] = catalog[case["id"]]["family"]
    current = runtime()
    if suite["pin"] != "leanprover/lean4:v" + current["lean"].split()[2].strip(","):
        raise ValueError("Pinned compiler differs from PATH")
    locked = dict(schema=1, corpus=corpus_hash, runtime=current, suite=suite)
    store(target, locked)
    print("Protocol", digest(encode(locked)))


def jobs(locked):
    suite = locked["suite"]
    lock_id = digest(encode(locked))
    for track, arms in sorted(suite["tracks"].items()):
        for rep in range(suite["repeats"]):
            for i, case in enumerate(suite["cases"]):
                first = (i+rep) % len(arms)
                for arm in arms[first:]+arms[:first]:
                    yield dict(protocol=lock_id, track=track, seed=suite["seed"]+rep, repeat=rep, arm=arm,
                               case=case, pin=suite["pin"], verifier=suite["verifier"],
                               timeout_s=suite["timeout_s"], threads=suite["threads"])


def stage(path, ref):
    path.mkdir(parents=True)
    for name, content in files(ref).items():
        (path/name).parent.mkdir(exist_ok=True)
        (path/name).write_bytes(content)


def stage_generator(gen, arm):
    stage(gen/"scripts", arm["commit"])
    if arm["mode"] == "external":
        (gen/"adapter.py").write_text(arm["code"])
    else:
        (gen/"adapter.py").write_bytes((HERE/"adapter.py").read_bytes())
    for i, artifact in enumerate(arm.get("artifacts", [])):
        data = Path(artifact["path"]).read_bytes()
        if digest(data) != artifact["sha256"]:
            raise ValueError("Changed training artifact")
        (gen/f"artifact-{i}").write_bytes(data)


def trial(job):
    # Preparation copies trusted engines. Both the adapter and independent verifier
    # get new directories per cell. No other run's files are supplied.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        gen = root/"generator"
        arm = job["arm"]
        stage(root/"verifier", job["verifier"])
        stage_generator(gen, arm)
        (root/"worker.py").write_bytes((HERE/"worker.py").read_bytes())
        return supervise("worker.py", root, job, job["timeout_s"], job["threads"])


def supervise(source, root, data, timeout, threads):
    env = {k: os.environ[k] for k in ("PATH", "LANG", "ELAN_HOME", "HOME") if k in os.environ}
    env.update(LEAN_NUM_THREADS=str(threads), GIT_ALLOW_PROTOCOL="file",
               MATHLIB_NO_CACHE_ON_UPDATE="1")
    started = time.monotonic()
    proc = subprocess.Popen([sys.executable, "-I", str(source)], cwd=root, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = proc.communicate(input=encode(data), timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        result = dict(status="timeout")
    except BaseException:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        raise
    else:
        if proc.returncode:
            result = dict(status="error", diagnostic=err.decode(errors="replace")[-1200:])
        else:
            result = dict(status="finished", **json.loads(out))
    result["wall_s"] = time.monotonic()-started
    return result


def execute(path, output):
    locked = read(path)
    corpus_hash, catalog, validate_sources = corpus(locked["suite"])
    if locked["corpus"] != corpus_hash or locked["runtime"] != runtime():
        raise ValueError("Corpus, compiler, Python or harness drift")
    validate(locked["suite"], catalog, validate_sources)
    checked_inputs(locked["suite"], path.parent)
    manifest = output/"manifest.json"
    expected = dict(locked=locked, machine=machine())
    if not manifest.exists():
        store(manifest, expected)
    if read(manifest) != expected:
        raise ValueError("Cannot mix protocols or machines")
    if locked["suite"].get("shared_audit"):
        target = output/"batch.json"
        if not target.exists():
            suite = locked["suite"]
            with tempfile.TemporaryDirectory() as tmp:
                result = supervise(HERE/"batch.py", Path(tmp),
                                   dict(locked=locked, output=str(output.resolve())),
                                   suite["timeout_s"], suite["threads"])
            store(target, dict(protocol=digest(encode(locked)), result=result))
        print(read(target)["result"]["status"], flush=True)
        return
    for job in jobs(locked):
        key = digest(encode(job))
        checkpoint = output/(key + ".json")
        if checkpoint.exists():
            if read(checkpoint)["job"] != key:
                raise ValueError("Wrong checkpoint")
            continue
        result = trial(job)
        store(checkpoint, dict(job=key, result=result))
        print(job["case"]["id"], job["track"], job["arm"]["id"], result["status"],
              round(result["wall_s"], 2), flush=True)


def report(output):
    manifest = read(output/"manifest.json")
    locked = manifest["locked"]
    if locked["suite"].get("shared_audit"):
        batch = read(output/"batch.json")
        if batch["protocol"] != digest(encode(locked)):
            raise ValueError("Wrong batch")
        return dict(machine=manifest["machine"], **batch)
    trials = []
    for job in jobs(locked):
        key = digest(encode(job))
        cell = read(output/(key + ".json"))
        if cell["job"] != key:
            raise ValueError("Wrong checkpoint")
        trials.append((job, cell["result"]))
    return dict(protocol=digest(encode(locked)), machine=manifest["machine"],
                tracks=summarize(locked["suite"], trials))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="action")
    freeze_cli = sub.add_parser("freeze")
    freeze_cli.add_argument("suite", type=Path)
    freeze_cli.add_argument("lock", type=Path)
    run_cli = sub.add_parser("run")
    run_cli.add_argument("lock", type=Path)
    run_cli.add_argument("output", type=Path)
    summary_cli = sub.add_parser("summarize")
    summary_cli.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze(args.suite, args.lock)
    elif args.action == "run":
        execute(args.lock, args.output)
    else:
        print(json.dumps(report(args.output), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
