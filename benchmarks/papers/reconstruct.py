"""Separate custodian utility for replication AFTER releasing the final list."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from . import _snapshot, _checked, FREEZE_SHA256
from .build import build, read_atom, STUDY
from .final_release import resolve


def fetch(editions, dest):
    """Read only the exact editions used for the original partition."""
    if not dest.exists():
        root = ElementTree.Element("{http://www.w3.org/2005/Atom}feed")
        for i in range(0, len(editions), 100):
            query = urlencode(dict(id_list=",".join(editions[i:i+100]), max_results=100))
            request = Request("https://export.arxiv.org/api/query?" + query,
                              headers={"User-Agent": "ProofRosetta/1.0 (metadata replication)"})
            with urlopen(request, timeout=90) as stream:
                response = ElementTree.fromstring(stream.read())
            root.extend(response.findall("{*}entry"))
            time.sleep(3.1)
        path = dest.with_suffix(".pending")
        ElementTree.ElementTree(root).write(path, encoding="utf-8")
    else:
        path = dest
    if sorted(x["edition"] for x in read_atom(path).values()) != sorted(editions):
        raise ValueError(f"Missing or changed arXiv editions for {dest.name}")
    if path != dest:
        path.replace(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("released", type=Path, help="Output of final_release.py")
    parser.add_argument("study", type=Path, help="Clean pinned lean-engineering-study checkout")
    parser.add_argument("cache", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    info, blobs = _snapshot()
    rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.study, text=True)
    if rev.strip() != STUDY or subprocess.check_output(
            ["git", "status", "--porcelain", "--", "artifacts"], cwd=args.study):
        parser.error("Expected clean pinned survey artifacts")
    released = json.loads(args.released.read_bytes())
    if released.get("freeze") != FREEZE_SHA256:
        parser.error("Expected released final list")
    artifacts = args.study / "artifacts"
    study = json.loads(_checked(artifacts / "lean_eligibility_t2.json", info["upstream_e2_sha256"]))
    if released["rows"] != resolve(study, json.loads(blobs["reserve.json"])):
        parser.error("Expected released final list")
    queries = json.loads(blobs["queries.json"])
    ids = [x["arxiv_id"] + "v1" for x in study["sampled_records"]
           if x["eligibility_class"][:2] in ("L1", "L2")]
    for i in range(0, len(ids), 100):
        queries[f"e2{i}"] = ids[i:i+100]
    args.cache.mkdir(exist_ok=True, parents=True)
    for key, editions in queries.items():
        fetch(editions, args.cache / (key + ".xml"))
    build(args.cache, artifacts, args.out)
    _checked(args.out / "freeze.json", FREEZE_SHA256)


if __name__ == "__main__":
    main()
