"""Read the pre-registered development pair and frozen paper inventory."""

from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEV_PAIR_SHA256 = "cbd75de81e85459e224901afb66082d5ff15443f9aacb866ba1b72d7315ffe2e"


def _checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Frozen paper data changed: {path.name}")
    return data


def load_pair():
    """The previously exposed development pair, independent of the larger freeze."""
    return json.loads(_checked(ROOT / "development.json", DEV_PAIR_SHA256))


FREEZE_SHA256 = "8d7172a9799e09c86f23c765e3603ddf047a6318c5c6624a5b90ae60307b9a1e"


def _snapshot(root=ROOT):
    manifest = json.loads(_checked(root / "freeze.json", FREEZE_SHA256))
    blobs = {name: _checked(root / name, digest)
             for name, digest in manifest["sha256"].items()}
    return manifest, blobs


def load():
    """Verify the freeze and return only training and development metadata."""
    import csv
    import io

    manifest, files = _snapshot()
    rows = json.loads(files["development.json"])
    for item in csv.DictReader(io.StringIO(files["papers.csv"].decode())):
        key = item.pop("id")
        if key in rows or item["split"] not in ("train", "dev"):
            raise ValueError("Unexpected published record")
        item["url"] = "https://arxiv.org/abs/" + item["edition"]
        # An arXiv ID can be assigned months after the Atom published date.
        # Preserve membership and flag uncertain first circulation separately.
        month = item["published"][2:7].replace("-", "")
        item["date_mismatch"] = key[:4] != month
        rows[key] = item
    # Formalization disclosures found by scanning the paper bodies after the
    # freeze. Do not change membership or transfer these projects into dev.
    exposed = {rows[k]["family"] for k in ("2609.04654", "2609.05847")}
    for row in rows.values():
        if row["family"] in exposed:
            row["exposed_solution"] = True
    counts = manifest["counts"]
    if len(rows) != counts["train"] + counts["dev"]:
        raise ValueError("Incomplete paper inventory")
    return rows


def validate_sources(target, sources):
    """Reject unknown IDs, mixed-split provenance and same-family data."""
    rows = load()
    if not isinstance(target, str) or target not in rows:
        raise ValueError("Unknown or embargoed target")
    if not isinstance(sources, (list, tuple)):
        raise ValueError("Supply all source paper IDs as a list")
    for key in sources:
        if not isinstance(key, str) or key not in rows or rows[key]["split"] != "train":
            raise ValueError("Unknown, development or embargoed source")
        if rows[key].get("exposed_solution"):
            raise ValueError("Previously exposed solution family")
        if rows[key]["date_mismatch"]:
            raise ValueError("Uncertain circulation date for training source")
        if rows[key]["family"] == rows[target]["family"]:
            raise ValueError("Same-family source")


def _hashes(values):
    import re

    if not isinstance(values, list) or not values or not all(
            isinstance(x, str) and re.fullmatch(r"[0-9a-f]{64}", x) for x in values):
        raise ValueError("Expected nonempty list of SHA-256 digests")
    return set(values)


def checked_artifact(target, forbidden_type_hashes, path, record):
    """Check provenance before opening an index, learning history or learned weights.

    The caller must trust the producer of the inventory. Include target, aliases
    and equivalents in forbidden_type_hashes. Hashes must use one normal form.
    Returns the exact bytes checked, so the caller need not reopen the path.
    """
    if record.get("freeze") != FREEZE_SHA256 or record.get("kind") not in (
            "index", "history", "weights", "proofs", "retrieval"):
        raise ValueError("Unknown provenance schema or corpus")
    if not record.get("papers"):
        raise ValueError("Missing training sources")
    validate_sources(target, record["papers"])
    if _hashes(forbidden_type_hashes) & _hashes(record.get("types")):
        raise ValueError("Target or equivalent statement in artifact")
    return _checked(Path(path), record.get("sha256"))
