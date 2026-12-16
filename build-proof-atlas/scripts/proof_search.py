"""Bounded draft search. Nothing in this module issues a Lean receipt."""
import bisect
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

from premises import Index, normalize, shape

HELPER = Path(__file__).with_name("Portfolio.lean").read_text(encoding="utf-8")
FORBIDDEN = re.compile(r"\b(sorry|admit|sorryAx|axiom|native_decide|unsafe|run_tac|elab|macro)\b|#")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def tactics(goal, hammer=False, ranked=True):
    hot = []
    if ranked:
        if re.search(r"\b(Nat|Int|Fin)\b|[ℕℤ]", goal) and re.search(r"[+%<>≠≤≥-]", goal):
            hot.append("omega")
        if "∧" in goal or "↔" in goal:
            hot.extend(["constructor <;> assumption", "constructor <;> simp_all"])
        if "*" in goal or "^" in goal:
            hot.extend(["ring", "positivity", "simp [Nat.mul_comm]"])
        if re.search(r"[<>≤≥]", goal):
            hot.extend(["linarith", "positivity"])
        if "∀" in goal or "→" in goal:
            hot.append("intros <;> assumption")
        if "List" in goal or "++" in goal:
            hot.append("simp")
    return list(dict.fromkeys(hot + [
        "rfl", "assumption", "simp", "decide", "omega", "simp_all", "grind", "ring",
        "linarith", "positivity", "aesop", "norm_num", "solve_by_elim", "intros",
        "constructor", "exact?", "apply?"] + (["hammer"] if hammer else [])))


class History:
    """Only reorder currently allowed tactics. Never replay evidence or arbitrary stored code."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS tries (
            scope TEXT, goal TEXT, norm TEXT, shape TEXT, path TEXT, status TEXT,
            detail TEXT, us INTEGER, stamp DEFAULT CURRENT_TIMESTAMP);
          CREATE INDEX IF NOT EXISTS by_shape ON tries(scope,shape);
          CREATE TABLE IF NOT EXISTS waves (
            scope TEXT, goals INTEGER, total_us INTEGER, stamp DEFAULT CURRENT_TIMESTAMP);
        """)

    def rank(self, scope, goal, options):
        rows = self.db.execute("""SELECT norm,path,status,us FROM tries WHERE scope=? AND shape=?
            ORDER BY rowid DESC LIMIT 256""", (scope, shape(goal)))
        scores = {t: 0 for t in options}
        for norm, path, status, cost in rows:
            route = json.loads(path)
            if not route or route[0] not in scores:
                continue
            if status == "closed":
                scores[route[0]] += (12 if norm == normalize(goal) else 4) / (1 + (cost or 0)/100000)
            elif len(route) == 1 and status in ("unavailable", "cycle", "failed"):
                scores[route[0]] -= 1
        return sorted(options, key=lambda t: -scores[t])

    def record(self, scope, goal, trace):
        with self.db:
            self.db.executemany("INSERT INTO tries VALUES (?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                [(scope, goal, normalize(goal), shape(goal), json.dumps(row["path"]),
                  row["status"], row["detail"], row["us"]) for row in trace])


def search(session, header, imports="import Std", context="", candidates=None, *,
           history=None, index=None, depth=2, width=2, budget=42, hammer=False,
           ranked=True, verbose=False, hint="", scope="", suggest=False, start=""):
    """Search for the body of one trusted theorem header (without := by)."""
    if not (1 <= depth <= 6 and 1 <= width <= 8 and 1 <= budget <= 256):
        raise ValueError("Expected depth 1–6, width 1–8, budget 1–256")
    if not header.strip() or FORBIDDEN.search(header + start):
        raise ValueError("Expected an unproved declaration header")
    started = time.monotonic()
    goal = hint or re.sub(r"^\s*(?:theorem|lemma)\s+\S+\s*", "", header)
    premises = []
    if candidates is None:
        options = tactics(goal, hammer, ranked)
        if not suggest:
            options = [t for t in options if t not in ("exact?", "apply?")]
        if index:
            db = index if isinstance(index, Index) else Index(index)
            premises = db.find(goal, 4)
            for hit in reversed(premises):
                name = hit["name"]
                if re.fullmatch(r"[\w'.]+", name):
                    options.insert(0, "apply " + name)
    else:
        if not isinstance(candidates, list):
            raise ValueError("Expected an array of tactic strings")
        options = list(dict.fromkeys(candidates))
    if not options or len(options) > 64 or any(not isinstance(t, str) or not t.strip()
            or len(t) > 1000 or "\n" in t or FORBIDDEN.search(t) for t in options):
        raise ValueError("Expected 1–64 single-line tactics without placeholders")
    scope = digest(str(session.root) + "\n" + (session.root / "lean-toolchain").read_text()
                   + imports + context + start + scope)
    memory = History(history) if history and not isinstance(history, History) else history
    if memory:
        options = memory.rank(scope, goal, options)
    args = ", ".join(json.dumps(t, ensure_ascii=False) for t in options)
    cmd = f"atlas_portfolio {depth} {width} {budget} {args}"
    if start:
        cmd = start + "\n  " + cmd
    draft = f"import Lean.Elab.Tactic.Basic\nimport Lean.Util.Sorry\n{imports}\n{HELPER}\n{context}\n{header} := by\n  {cmd}\n"
    report = session.check(draft)
    messages = report["diagnostics"]
    errors = [d["message"][:400] for d in messages if d.get("severity") == 1]
    traces = [d["message"][13:] for d in messages if d["message"].startswith("ATLAS_RESULT ")]
    if len(traces) != 1:
        raise RuntimeError("Portfolio unavailable, check imports and header: " + str(errors[:3]))
    raw = json.loads(traces[0])
    trace = raw["trace"]
    if raw["proof"] and errors:
        trace[-1].update(status="failed", detail=errors[0])
        raw["proof"] = None
    if memory:
        memory.record(scope, goal, trace)
    partial = [a for a in trace if a["status"] == "progress"]
    if start and raw["proof"]:
        raw["proof"] = [start, *raw["proof"]]
    result = dict(draft=True, proof=raw["proof"], attempts=len(trace),
                  cycles=sum(a["status"] == "cycle" for a in trace),
                  elapsed_ms=round(1000*(time.monotonic()-started), 2))
    if not raw["proof"]:
        result.update(goal=raw["goal"][:800], premises=premises, errors=errors[:2],
                      next=min(partial, key=lambda a: len(a["detail"]), default=None))
    if verbose:
        result.update(trace=trace, goal=raw["goal"], premises=premises)
    return result


def routes(goal):
    """Small, local lemma compositions for common calculations outside linear arithmetic."""
    ts = []
    if "Nat" in goal or "ℕ" in goal:
        if "^" in goal and ("≤" in goal or "≥" in goal):
            ts += ["apply Nat.pow_le_pow_right <;> omega", "apply Nat.pow_le_pow_left <;> omega"]
        if "*" in goal and "<" in goal:
            ts += ["apply Nat.mul_pos <;> omega"]
    if ("Int" in goal or "ℤ" in goal) and "≤" in goal:
        if "*" in goal:
            ts += ["apply (fun y : Int => show 0 ≤ y*y from by "
                   "simpa only [Int.pow_succ, Int.pow_one, Int.pow_zero, Int.one_mul] using Int.sq_nonneg y)"]
        if "^" in goal:
            ts += ["apply Int.pow_nonneg_of_even <;> omega"]
    if "List" in goal or "++" in goal:
        ts += ["simp_all"]
    return ts


def sweep(session, headers, imports="import Std", context="", *, starts=None, hints=None, ranked=True, enhanced=True, history=None, scope=""):
    """Try inexpensive bundled Lean tactics across independent obligations in one edit.

    No helper imports. Strictly separate examples so a failed earlier example cannot
    supply a bogus prerequisite. Replay any selected script in the real declaration.
    """
    if not 1 <= len(headers) <= 128:
        raise ValueError("Supply 1–128 headers")
    starts = starts or [""] * len(headers)
    hints = hints or headers
    if len(starts) != len(headers) or len(hints) != len(headers):
        raise ValueError("Missing sweep prefixes or hints")
    memory = History(history) if history and not isinstance(history, History) else history
    if memory:
        scope = digest(json.dumps([str(session.root), (session.root/"lean-toolchain").read_text(),
                                   imports, context, scope]))
    basic = {"rfl", "simp", "assumption", "omega", "grind", "decide", "simp_all",
             "constructor <;> assumption", "intros <;> assumption", "simp [Nat.mul_comm]"}
    text = f"{imports}\n{context}\n"
    begin, choices = [], []
    for i, header in enumerate(headers):
        if FORBIDDEN.search(header + starts[i]):
            raise ValueError("Invalid sweep input")
        example = re.sub(r"^(?:lemma|theorem)\s+[\w.']+\s*", "example ", header)
        if not example.startswith("example "):
            raise ValueError("Expected a simple Lean theorem header")
        ts = [t for t in tactics(hints[i], ranked=ranked) if t in basic]
        if enhanced:
            ts = list(dict.fromkeys(routes(hints[i]) + ts))
        if memory:
            ts = memory.rank(scope, hints[i], ts)
        choices.append(ts)
        begin.append(text.count("\n"))
        text += example + " := by\n"
        if starts[i]:
            text += "  " + starts[i] + "\n"
        text += "  first\n" + "".join(f'  | ({t}; done; trace "ATLAS_PICK {i} {j}")\n'
                                        for j, t in enumerate(ts))
    start_ns = time.monotonic_ns()
    report = session.check(text)
    total_us = (time.monotonic_ns() - start_ns)//1000
    results = [dict(draft=True, proof=None, attempts=len(ts)) for ts in choices]
    failed = set()
    for d in report["diagnostics"]:
        idx = bisect.bisect_right(begin, d["range"]["start"]["line"]) - 1
        if d.get("severity") == 1 or "uses `sorry`" in d["message"]:
            if idx < 0:
                raise RuntimeError(d["message"][:400])
            failed.add(idx)
            results[idx]["error"] = d["message"][:250]
        pick = re.fullmatch(r"ATLAS_PICK (\d+) (\d+)", d["message"].strip())
        if pick and int(pick[1]) == idx:
            j = int(pick[2])
            results[idx].update(attempts=j+1, proof=([starts[idx]] if starts[idx] else []) + [choices[idx][j]])
    for idx in failed:
        results[idx]["proof"] = None
    if memory:
        # Lean's first combinator discloses the selected index. Per-tactic latency
        # cannot be inferred here. Keep the shared transaction time separately.
        with memory.db:
            memory.db.execute("INSERT INTO waves VALUES (?,?,?,CURRENT_TIMESTAMP)",
                              (scope, len(headers), total_us))
        for goal, ts, result in zip(hints, choices, results):
            trace = []
            for i, tactic in enumerate(ts[:result["attempts"]]):
                won = result["proof"] and i+1 == result["attempts"]
                trace.append(dict(path=[tactic], status="closed" if won else "failed", us=None,
                                  detail=result.get("error", "") if i == len(ts)-1 else ""))
            memory.record(scope, goal, trace)
    return results
