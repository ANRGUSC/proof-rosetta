"""Immutable, paper-derived development obligations. No proof bodies or imports beyond Std."""

from hashlib import sha256
import json
from pathlib import Path

LOCK = "3d67f09b733614c1cca0e8da563afc139b8865a28139ca2117cc367e2e46ec01"
DATA = Path(__file__).with_name("dev.json")


def records():
    """Verify raw bytes before passing any input to the prover."""
    data = DATA.read_bytes()
    if sha256(data).hexdigest() != LOCK:
        raise ValueError("Modified development cases or source metadata")
    return json.loads(data)


def cases():
    """Return the same triples as benchmarks/tasks.py without source annotations."""
    return [(r["name"], r["binders"], r["claim"]) for r in records()]
