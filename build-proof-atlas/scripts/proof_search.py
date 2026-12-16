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


def family(goal):
    """Coarse ranking features only. Never substitute proofs based on shape."""
    tokens = set(normalize(goal).split())
    return digest(" ".join(sorted(tokens & set(
        "Nat Int Real Rat List Fin Set Bool ∃ ∀ ∈ ∧ ∨ → ↔ = ≠ < ≤ ≥ > + - * / ^ %".split()))))


def tactic_class(tactic):
    if tactic.startswith(("apply ", "rw [", "induction ", "cases ", "solve_by_elim [")):
        return tactic.split(" ", 1)[0] + (" <;> " + tactic.split("<;>")[-1].strip() if "<;>" in tactic else "")
    return tactic


class History:
    """Only reorder currently allowed tactics. Never replay evidence or arbitrary stored code."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS tries (
            scope TEXT, goal TEXT, norm TEXT, shape TEXT, path TEXT, status TEXT,
            detail TEXT, us INTEGER, stamp DEFAULT CURRENT_TIMESTAMP);
          CREATE INDEX IF NOT EXISTS by_shape ON tries(scope,shape);
          CREATE TABLE IF NOT EXISTS policy (
            scope TEXT, family TEXT, action TEXT, wins INTEGER, losses INTEGER, credit REAL,
            PRIMARY KEY(scope,family,action));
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
        summary = {act: credit/(4+w+l) for act, w, l, credit in self.db.execute(
            "SELECT action,wins,losses,credit FROM policy WHERE scope=? AND family=?",
            (scope, family(goal)))}
        for t in options:
            # Weak smoothing breaks ties. An exact-shape win still dominates.
            scores[t] += summary.get("t:"+t, 0) + .25*summary.get("c:"+tactic_class(t), 0)
        return sorted(options, key=lambda t: -scores[t])

    def record(self, scope, goal, trace):
        updates = []
        group = family(goal)
        for row in trace:
            path = row["path"]
            win = row["status"] == "closed"
            if not path or (not win and (len(path) != 1 or row["status"] not in
                                           ("failed", "unavailable", "cycle", "incomplete"))):
                continue
            credit = (1 if win else -.15) / (1+(row["us"] or 0)/100000)
            for action in ("t:"+path[0], "c:"+tactic_class(path[0])):
                updates.append((scope, group, action, int(win), int(not win), credit))
        with self.db:
            self.db.executemany("""INSERT INTO policy VALUES (?,?,?,?,?,?)
                ON CONFLICT(scope,family,action) DO UPDATE SET
                wins=wins+excluded.wins,losses=losses+excluded.losses,credit=credit+excluded.credit""", updates)
            self.db.executemany("INSERT INTO tries VALUES (?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                [(scope, goal, normalize(goal), shape(goal), json.dumps(row["path"]),
                  row["status"], row["detail"], row["us"]) for row in trace])


def open_index(value):
    """Detect the immutable elaborated DB without changing it or requiring FTS5."""
    if value is None or hasattr(value, "find_live") or isinstance(value, Index):
        return value
    path = Path(value)
    if not path.is_file():
        raise ValueError("Build the requested index first")
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)
    try:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='semantic_decls'").fetchone():
            from semantic import SemanticIndex
            return SemanticIndex(path)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lemmas'").fetchone():
            raise ValueError("Unrecognized premise index")
    finally:
        db.close()
    return Index(path, readonly=True)


def usable(name):
    return (isinstance(name, str) and len(name) < 120
            and re.fullmatch(r"[^\W\d][\w']*(?:\.[\w']+)*", name)
            and not FORBIDDEN.search(name))


def premise_options(hits):
    """Specialize by unification, then try joint rewrites and dependency groups."""
    names = [h["name"] for h in hits if usable(h["name"])][:6]
    if not names:
        return []
    options = ["apply " + n for n in names]
    for h in hits[:3]:
        group = [n for n in h.get("references", []) if usable(n) and n not in names][:2]
        if group and usable(h["name"]):
            options.append("solve_by_elim [" + ", ".join([h["name"], *group]) + "]")
    joint = ", ".join(names[:4])
    options.extend(["solve_by_elim ["+joint+"]", "simp only ["+joint+"] <;> omega"])
    for name in names[:4]:
        options.extend(["rw ["+name+"]", "apply "+name+" <;> omega"])
    return list(dict.fromkeys(options))


def agent_context(goal, hits, partial=None, limit=1800):
    """Bounded evidence for the next reasoning step. Never include bodies or local paths."""
    out = {"goal": goal[:600], "groups": []}
    if partial:
        out["residual"] = partial["detail"][:300]
    for h in hits:
        if not usable(h["name"]):
            continue
        row = {"name": h["name"], "signature": h["signature"][:240],
               "related": [x for x in h.get("references", []) if usable(x)][:3]}
        if len(json.dumps(out, ensure_ascii=False))+len(json.dumps(row, ensure_ascii=False))+2 > limit:
            break
        out["groups"].append(row)
    return out


def introduce_binders(goal):
    """Retain usable induction names when unfolding a quantified statement constant."""
    text = goal.lstrip()
    if not text.startswith("∀"):
        return "intros"
    text = text[1:].lstrip()
    names = []
    while text.startswith("("):
        level = 0
        for stop, char in enumerate(text):
            level += (char == "(") - (char == ")")
            if not level:
                break
        if level:
            return "intros"
        block, colon, _ = text[1:stop].partition(":")
        variables = block.split()
        if not colon or not variables or any(
            not re.fullmatch(r"[^\W\d][\w']*", v) or v == "_" or not usable(v) for v in variables
        ):
            return "intros"
        names.extend(variables)
        text = text[stop+1:].lstrip()
    if not text.startswith(",") or not names or len(set(names)) != len(names) or len(names) > 64:
        return "intros"
    return "intro " + " ".join(names)


def decomposition(goal):
    """Generate structural inductions and local case splits only for visible binders."""
    ts = []
    if "∃" in goal and ("Nat" in goal or "ℕ" in goal):
        ts.extend(["exact Nat.exists_eq_add_of_le (by omega)", "apply Exists.intro 0 <;> grind"])
    if "if " in goal:
        ts.append("split <;> grind")
    if "↔" in goal or "∧" in goal:
        ts.append("constructor <;> grind")
    for block, ty in reversed(re.findall(r"\(([\w' ]+)\s*:\s*(Nat|ℕ|List|Bool)\b", goal)):
        for var in reversed(block.split()):
            if not usable(var):
                continue
            if ty == "Bool":
                ts.append(f"cases {var} <;> grind")
            else:
                if ty != "List" and "*" in goal and "∀" in goal:
                    ts.append(f"induction {var} <;> grind [Nat.succ_mul]")
                ts.append(f"induction {var} <;> grind")
                ts.append(f"induction {var} <;> simp_all")
            if len(ts) >= 6:
                return ts
    return ts


def batch_refine(session, headers, imports="import Std", context="", *, starts=None, hints=None,
                 history=None, scopes=None, index=None, heartbeats=10000):
    """Try induction before retrieval. Only unresolved goals pay the live query cost."""
    n = len(headers)
    starts, hints, scopes = starts or [""]*n, hints or headers, scopes or [""]*n
    if not 1 <= n <= 128 or any(len(x) != n for x in (starts, hints, scopes)):
        raise ValueError("Expected 1–128 aligned refinement inputs")
    rows = sweep(session, headers, imports, context, starts=starts, hints=hints, history=history,
                 scope=scopes, menus=[decomposition(g)+["solve_by_elim"] for g in hints],
                 heartbeats=heartbeats)
    for r in rows:
        r.update(strategy="decomposition")
    pending = [i for i, r in enumerate(rows) if not r["proof"]]
    if not pending or index is None:
        return rows
    def select(items):
        return [items[i] for i in pending]
    db = open_index(index() if callable(index) else index)
    if db is None:
        return rows
    if hasattr(db, "find_batch"):
        hits = db.find_batch(session, select(headers), imports, context, starts=select(starts), limit=6)
        method = "semantic"
    else:
        hits, method = [db.find(g, 6) for g in select(hints)], "lexical"
    if len(hits) != len(pending):
        raise ValueError("Misaligned retrieval results")
    work, menus, groups = [], [], {}
    for i, candidates in zip(pending, hits):
        groups[i] = agent_context(hints[i], candidates)
        rows[i].update(retrieval=method, premise_count=len(candidates),
                       reasoning_context=groups[i])
        options = premise_options(candidates)
        if options:
            work.append(i)
            menus.append(options)
    if work:
        pending = work
        extra = sweep(session, select(headers), imports, context, starts=select(starts),
                      hints=select(hints), history=history, scope=select(scopes),
                      menus=menus, heartbeats=heartbeats)
        for i, r in zip(work, extra):
            r.update(strategy="composition", retrieval=method, premise_count=rows[i]["premise_count"],
                     attempts=r["attempts"]+rows[i]["attempts"], reasoning_context=groups[i])
            rows[i] = r
    return rows


def refine(session, headers, imports="import Std", context="", *, starts=None, hints=None,
           history=None, scopes=None, index=None, mode="best_first"):
    """One batched live query and composition wave before individual branching."""
    n = len(headers)
    starts, hints, scopes = starts or [""]*n, hints or headers, scopes or [""]*n
    if not 1 <= n <= 128 or any(len(x) != n for x in (starts, hints, scopes)):
        raise ValueError("Expected 1–128 aligned refinement inputs")
    if any(FORBIDDEN.search(h+" "+s) for h, s in zip(headers, starts)):
        raise ValueError("Invalid refinement input")
    db = open_index(index)
    if hasattr(db, "find_batch"):
        hits = db.find_batch(session, headers, imports, context, starts=starts, limit=6)
        method = "semantic"
    elif db:
        hits = [db.find(g, 6) for g in hints]
        method = "lexical"
    else:
        hits = [[] for _ in headers]
        method = None
    menus = [premise_options(p) + decomposition(g) + ["solve_by_elim"] for p, g in zip(hits, hints)]
    rows = sweep(session, headers, imports, context, starts=starts, hints=hints,
                 history=history, scope=scopes, menus=menus)
    for i, row in enumerate(rows):
        if row["proof"]:
            row.update(strategy="composition")
            if hits[i]:
                row["groups"] = agent_context("", hits[i])["groups"]
        else:
            rows[i] = search(session, headers[i], imports, context, history=history,
                             start=starts[i], hint=hints[i], scope=scopes[i], mode=mode,
                             retrieved=hits[i])
            rows[i]["attempts"] += row["attempts"]
        if method:
            rows[i].update(retrieval=method, premise_count=len(hits[i]))
    return rows


def search(session, header, imports="import Std", context="", candidates=None, *,
           history=None, index=None, depth=2, width=2, budget=42, hammer=False,
           ranked=True, verbose=False, hint="", scope="", suggest=False, start="",
           mode="beam", retrieved=None):
    """Search for the body of one trusted theorem header (without := by)."""
    if not (1 <= depth <= 6 and 1 <= width <= 8 and 1 <= budget <= 256):
        raise ValueError("Expected depth 1–6, width 1–8, budget 1–256")
    if not header.strip() or FORBIDDEN.search(header + " " + start):
        raise ValueError("Expected an unproved declaration header")
    started = time.monotonic()
    goal = hint or re.sub(r"^\s*(?:theorem|lemma)\s+\S+\s*", "", header)
    premises = []
    if candidates is None:
        options = tactics(goal, hammer, ranked)
        if not suggest:
            options = [t for t in options if t not in ("exact?", "apply?")]
        if retrieved is not None:
            premises = retrieved
        elif index:
            db = open_index(index)
            premises = (db.find_live(session, header, imports, context, start=start, limit=6)
                        if hasattr(db, "find_live") else db.find(goal, 6))
        extra = premise_options(premises)
        if retrieved is not None:
            # Keep applications and rewrites that may have opened useful subgoals.
            extra = [t for t in extra if t.startswith(("apply ", "rw ")) and "<;>" not in t]
            options = ["assumption", "rfl", "omega", "simp_all", "grind", "constructor",
                       "intros", "simp", "solve_by_elim", "ring", "linarith", "positivity", "aesop"]
        options = list(dict.fromkeys(extra + options))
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
    if mode not in ("beam", "best_first"):
        raise ValueError("Expected beam or best_first")
    args = ", ".join(json.dumps(t, ensure_ascii=False) for t in options)
    cmd = f"atlas_portfolio {depth} {width} {budget} {int(mode == 'best_first')} {args}"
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
    result["strategy"] = mode
    if candidates is None and index and retrieved is None:
        result.update(retrieval="semantic" if hasattr(db, "find_live") else "lexical",
                      premise_count=len(premises))
    if not raw["proof"]:
        result.update(goal=raw["goal"][:800], premises=premises, errors=errors[:2],
                      next=min(partial, key=lambda a: len(a["detail"]), default=None))
        result["reasoning_context"] = agent_context(raw["goal"], premises, result["next"])
    if verbose:
        result.update(trace=trace, goal=raw["goal"], premises=premises)
    return result


def local_chains(prefix, goal):
    """A bounded join of scheduled facts. Try rewriting before proof search."""
    facts = list(dict.fromkeys(re.findall(r"\bhave (pr[0-9]+) :=", prefix)))[:4]
    if len(facts) < 2:
        return []
    closes = ["apply Int.lt_of_sub_pos; "] if ("Int" in goal or "ℤ" in goal) and "<" in goal else []
    closes.append("")
    return [f"{begin}rw [{a}]; apply {b} <;> assumption"
            for begin in closes for a in facts for b in facts if a != b][:12]


def routes(goal):
    """Small, local lemma compositions for common calculations outside linear arithmetic."""
    ts = []
    # These routes normalize the shape before handing side conditions to Lean.
    if ("Int" in goal or "ℤ" in goal) and "*" in goal and "<" in goal:
        ts.append("apply Int.mul_pos <;> (repeat' first | omega | apply Int.mul_pos | "
                  "apply Int.mul_nonneg | apply Int.add_pos_of_pos_of_nonneg | apply Int.add_nonneg)")
    if "^" in goal:
        for kind in ("Int", "Nat"):
            if kind not in goal and {"Int":"ℤ", "Nat":"ℕ"}[kind] not in goal:
                continue
            if "*" in goal and "=" in goal:
                ts += [f"rw [← {kind}.pow_mul, Nat.mul_comm]", f"rw [{kind}.mul_pow]"]
            if "+" in goal and ("≤" in goal or "<" in goal):
                ts += [f"simp only [{kind}.pow_succ] <;> grind"]
    if "Nat" in goal or "ℕ" in goal:
        if "∃" in goal and "≤" in goal:
            ts += ["exact Nat.exists_eq_add_of_le (by omega)"]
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


def sweep(session, headers, imports="import Std", context="", *, starts=None, hints=None, ranked=True, enhanced=True, history=None, scope="", menus=None, heartbeats=None):
    """Try inexpensive bundled Lean tactics across independent obligations in one edit.

    No helper imports. Strictly separate examples so a failed earlier example cannot
    supply a bogus prerequisite. Replay any selected script in the real declaration.
    """
    if not 1 <= len(headers) <= 128:
        raise ValueError("Supply 1–128 headers")
    if heartbeats is not None and (type(heartbeats) is not int or not 1000 <= heartbeats <= 200000):
        raise ValueError("Expected a draft budget of 1000–200000 heartbeats")
    starts = starts or [""] * len(headers)
    hints = hints or headers
    if len(starts) != len(headers) or len(hints) != len(headers):
        raise ValueError("Missing sweep prefixes or hints")
    if menus is not None and (len(menus) != len(headers) or any(
            not 1 <= len(ts) <= 64 or any(not isinstance(t, str) or not t.strip() or len(t)>1000
                                         or "\n" in t or FORBIDDEN.search(t) for t in ts)
            for ts in menus)):
        raise ValueError("Invalid sweep menus")
    memory = History(history) if history and not isinstance(history, History) else history
    if memory:
        scope = digest(json.dumps([str(session.root), (session.root/"lean-toolchain").read_text(),
                                   imports, context, scope]))
    basic = {"rfl", "simp", "assumption", "omega", "grind", "decide", "simp_all",
             "constructor <;> assumption", "intros <;> assumption", "simp [Nat.mul_comm]"}
    text = f"{imports}\n{context}\n"
    begin, choices = [], []
    for i, header in enumerate(headers):
        if FORBIDDEN.search(header + " " + starts[i]):
            raise ValueError("Invalid sweep input")
        example = re.sub(r"^(?:lemma|theorem)\s+[\w.']+\s*", "example ", header)
        if not example.startswith("example "):
            raise ValueError("Expected a simple Lean theorem header")
        ts = [t for t in tactics(hints[i], ranked=ranked) if t in basic]
        if enhanced:
            # Keep cheap closers ahead of synthesized nonlinear decompositions.
            fast = [t for t in ts if t in ("omega", "rfl", "assumption")]
            ts = list(dict.fromkeys(fast + local_chains(starts[i], hints[i]) + routes(hints[i]) + ts))
        if menus is not None:
            ts = list(dict.fromkeys(menus[i]))
        if memory:
            ts = memory.rank(scope, hints[i], ts)
        choices.append(ts)
        begin.append(text.count("\n"))
        if heartbeats is not None:
            text += f"set_option maxHeartbeats {heartbeats} in\n"
        text += example + " := by\n"
        if starts[i]:
            text += "  " + starts[i] + "\n"
        text += "  first\n" + "".join(f'  | ({t}; done; trace "ATLAS_PICK {i} {j}")\n'
                                        for j, t in enumerate(ts))
    start_ns = time.monotonic_ns()
    report = session.check(text)
    total_us = (time.monotonic_ns() - start_ns)//1000
    results = [dict(draft=True, proof=None, attempts=len(ts), strategy="sweep") for ts in choices]
    failed = set()
    for d in report["diagnostics"]:
        idx = bisect.bisect_right(begin, d["range"]["start"]["line"]) - 1
        if d.get("severity") == 1 or "uses `sorry`" in d["message"]:
            if idx < 0:
                raise RuntimeError(d["message"][:400])
            failed.add(idx)
            results[idx]["error"] = d["message"][:250]
        pick = re.fullmatch(r"ATLAS_PICK (\d+) (\d+)", d["message"].strip())
        if pick and int(pick[1]) == idx and 0 <= idx < len(choices) and int(pick[2]) < len(choices[idx]):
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
