"""Read-only projection of one auto_prove.py run for a public atlas.

Do not copy the input to dist. A matching statement digest identifies the
proposition the report names, never the origin or correctness of a draft.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re


def _metric(source, key):
    value = source[key]
    if key in ("elapsed_ms", "search_s", "independent_s", "startup_s", "import_s"):
        if type(value) in (float, int) and 0 <= value <= 2**53-1 and math.isfinite(value):
            return value
    elif type(value) is int and 0 <= value <= 2**53-1:
        return value
    raise ValueError(f"Invalid search report metric {key}")


def _project(row):
    if not isinstance(row, dict) or row.get("draft") is not True:
        raise ValueError("Expected draft search results")
    for key in ("proof", "negation"):
        if row.get(key) is not None and (not isinstance(row[key], list) or not row[key]
                                        or not all(isinstance(s, str) and s.strip() for s in row[key])):
            raise ValueError(f"Invalid draft {key}")
    if sum(bool(row.get(k)) for k in ("proof", "negation", "blocked")) > 1:
        raise ValueError("Conflicting search outcomes")
    public = dict(outcome=("Negation candidate" if row.get("negation") else
                           "Proof candidate" if row.get("proof") else
                           "Blocked" if row.get("blocked") else "No candidate"))
    for key in ("attempts", "cycles", "premise_count", "elapsed_ms"):
        if key in row:
            public[key] = _metric(row, key)
    if row.get("retrieval") in ("semantic", "lexical"):
        public["retrieval"] = row["retrieval"]
    if row.get("strategy") in ("sweep", "composition", "beam", "best_first"):
        public["strategy"] = row["strategy"]
    return public


def project_report(path, locks):
    """Require a nonempty, exact result/lock join. Reject a mixed revision wholesale."""
    raw = Path(path).read_bytes()
    report = json.loads(raw)
    if (not isinstance(report, dict) or report.get("draft") is not True
            or report.get("requires_audit") is not True
            or not isinstance(report.get("locks"), dict)
            or not isinstance(report.get("results"), dict) or not report["results"]
            or report["results"].keys() != report["locks"].keys()):
        raise ValueError("Expected one auto_prove.py --run draft report with matching results and locks")
    for cid, digest in report["locks"].items():
        if (not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or locks.get(cid) != digest):
            raise ValueError(f"{cid}: missing or outdated search report statement lock")
    rows = {cid: _project(row) for cid, row in report["results"].items()}
    pool = report.get("pool", {})
    if not isinstance(pool, dict):
        raise ValueError("Invalid search report pool")
    timing = {k: _metric(pool, k) for k in ("workers", "workers_requested", "search_s",
              "independent_s", "batches", "retries", "context_hits", "sent_bytes", "received_bytes", "starts",
              "startup_s", "import_s", "peak_busy", "threads", "context_bytes_reused")
              if k in pool}
    if pool.get("backend") in ("shared", "lsp"):
        timing["backend"] = pool["backend"]
    return dict(sha256=hashlib.sha256(raw).hexdigest(), pool=timing, rows=rows)


def _timing(pool, has_proofs):
    """Only split wall-clock intervals that are measured and disjoint."""
    stages = []
    if "search_s" in pool:
        search, startup = pool["search_s"], pool.get("startup_s", 0)
        if pool.get("backend") == "shared" and 0 < startup <= search:
            stages.extend([("startup", "Startup", startup), ("search", "Remaining search", search-startup)])
        else:
            stages.append(("search", "Search including any startup", search))
    if "independent_s" in pool and has_proofs:
        stages.append(("check", "Independent check", pool["independent_s"]))
    total = sum(duration for _, _, duration in stages)
    if len(stages) < 2 or not total:
        return "".join(f"<p>{label} {duration:.3f} s</p>" for _, label, duration in stages)
    bars = "".join(f'<span class="stage-{key}" style="width:{100*duration/total:.4f}%"></span>'
                   for key, _, duration in stages)
    labels = "".join(f'<span><i aria-hidden="true" class="stage-{key}"></i>{label} {duration:.3f} s</span>'
                     for key, label, duration in stages)
    return (f'<div class="stage-bar" aria-hidden="true">{bars}</div>'
            f'<div class="stage-labels">{labels}</div>')


def dashboard(report):
    """All strings below derive from numbers, fixed labels and a hex digest."""
    pool, rows = report["pool"], report["rows"].values()
    counts = Counter(row["outcome"] for row in rows)
    fields = [("Claims in run", len(rows)), ("Proof candidates", counts["Proof candidate"]),
              ("Negation candidates", counts["Negation candidate"]),
              ("No candidate", counts["No candidate"]), ("Blocked", counts["Blocked"])]
    numbers = "".join(f"<div><dt>{label}</dt><dd>{n}</dd></div>" for label, n in fields)
    details = []
    if "workers" in pool:
        details.append(f'{pool["workers"]} worker' + ("s" if pool["workers"] != 1 else "")
                       + (" (adaptive)" if pool.get("workers_requested") == 0 else ""))
    if "backend" in pool:
        details.append({"shared": "Shared environment", "lsp": "Language server"}[pool["backend"]])
    resources = []
    for key, label in (("startup_s", "Startup"), ("import_s", "Imports")):
        if key in pool:
            resources.append(f"{label} {pool[key]:.3f} s")
    for key, label in (("threads", "Threads"), ("peak_busy", "Peak busy workers"), ("batches", "Batches"),
                       ("retries", "Retries"), ("starts", "Starts"), ("context_hits", "Context hits"),
                       ("context_bytes_reused", "Context bytes reused"), ("sent_bytes", "Bytes sent"),
                       ("received_bytes", "Bytes received")):
        if key in pool:
            resources.append(f"{label} {pool[key]:,}")
    if any("retrieval" in r for r in rows):
        for mode in ("semantic", "lexical"):
            n = sum(r.get("retrieval") == mode for r in rows)
            if n:
                details.append(f'{mode.title()} retrieval on {n} claim' + ("s" if n != 1 else ""))
    return ('<section id="draft-search"><h2>Draft search</h2>'
            '<p>One reported run against the current statements. Candidates require an audit. '
            'Only audited results count toward completion.</p>'
            f'<dl class="search-metrics">{numbers}</dl>'
            + ('<p class="search-pool">' + ' · '.join(details) + '</p>' if details else '')
            + _timing(pool, counts["Proof candidate"])
            + '<details><summary>Resources and report fingerprint</summary>'
            + ('<p>' + ' · '.join(resources) + '</p>' if resources else '')
            + f'<code>SHA-256 {report["sha256"]}</code></details></section>')
