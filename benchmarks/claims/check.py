"""Check the development lock and independently written propositions outside search."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from . import LOCK, cases, records

READINGS_LOCK = "50a1a78c8c97c0b6a4a627bddf02be09cea3b79b9fdd93905c4cd8168789a0f8"
EXPECTED = Path(__file__).with_name("expected.json")
SOURCES = {
    "markov": ("43e9c0b1556e4fee4560b6154cd3cd470ec18f9f", "lean/BlockHierarchy"),
    "tina": ("fb39d6f615e823e8fa8d620932bdaad3f6a18ab7", "papers/arxiv-v3/lean/TinaV2"),
}


def readings():
    """Additional type checks for an independent final Lean process. Never fed to search."""
    data = EXPECTED.read_bytes()
    if sha256(data).hexdigest() != READINGS_LOCK:
        raise ValueError("Modified secondary readings")
    expected = json.loads(data)
    if list(expected) != [name for name, _, _ in cases()]:
        raise ValueError("Missing or duplicated cases")
    return expected


def check_types():
    # The unnamed proof hypotheses in the secondary readings become named but
    # syntactically unused binders in the first. Suppress only this style lint.
    lines = ["import Std", "set_option linter.unusedVariables false"]
    expected = readings()
    for name, binders, claim in cases():
        lines.append(f"example : (∀ {binders}, {claim}) = ({expected[name]}) := rfl")
    with tempfile.TemporaryDirectory() as root:
        subprocess.run(["lean", "-j2", "-DwarningAsError=true", "--stdin"],
                       input="\n".join(lines) + "\n", text=True, cwd=root,
                       timeout=120, check=True)


def check_sources(paper, checkout):
    """Optional provenance check. Read committed blobs in a separate curator checkout."""
    commit, base = SOURCES[paper]
    files = {}
    for row in records():
        if not row["name"].startswith(paper + "_"):
            continue
        path = base + "/" + row["source"]
        if path not in files:
            source = subprocess.check_output(["git", "-C", str(checkout), "cat-file", "blob",
                                              f"{commit}:{path}"], timeout=30)
            files[path] = source.splitlines(keepends=True)
        start, end = row["lines"]
        data = b"".join(files[path][start - 1:end])
        if sha256(data).hexdigest() != row["span_sha256"]:
            raise ValueError(f"Source mismatch for {row['name']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for project in SOURCES:
        parser.add_argument("--" + project, type=Path, metavar="GIT_CHECKOUT")
    args = parser.parse_args()
    check_types()
    print(f"{len(cases())} development types agree by definitional equality")
    print(f"inputs   {LOCK}\nreadings {READINGS_LOCK}")
    for paper, checkout in vars(args).items():
        if checkout is not None:
            check_sources(paper, checkout)
            print(f"{paper} source hashes match {SOURCES[paper][0]}")
