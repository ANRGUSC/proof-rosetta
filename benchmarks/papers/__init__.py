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
