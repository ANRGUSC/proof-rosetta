"""Incremental local premise search. Approximate source parsing is never audit evidence."""
import argparse
import hashlib
from difflib import SequenceMatcher
import os
from pathlib import Path
import re
import sqlite3

from audit_lean import strip_lean_comments_and_strings


def raise_io(error):
    raise error


SYMBOLS = {"ℕ": "Nat", "ℤ": "Int", "ℝ": "Real", "ℚ": "Rat", "ℂ": "Complex",
           "HAdd.hAdd": "+", "HMul.hMul": "*", "LE.le": "≤", "LT.lt": "<", "Eq": "=",
           "HPow.hPow": "^", "And": "∧", "Or": "∨"}
TOKEN = re.compile(r"[\w']+(?:\.[\w']+)*|[+*/^≤≥<>=≠∈∉→↔∧∨∀∃∑∏∩∪⁻%-]")
BINDER = re.compile(r"[(\[{∀∃]\s*([\w' ]+?)\s*:")
DECL = re.compile(r"(?m)^[ \t]*(?:@\[[^\n]*?\]\s*)?(?:(?:private|protected|noncomputable|public)\s+)*"
                  r"(theorem|lemma|def|abbrev|namespace|section|end)\b[ \t]*([\w.']*)")
NAME = re.compile(r"[A-Za-z_\u0080-\uffff][\w']*(?:\.[\w']+)*")


def normalize(text, general=False):
    """Alpha and whitespace insensitive for simple explicit binders. Ranking only."""
    text = re.sub(r"^\s*:\s*∀\s*(?=\()", "", text)
    binders = {}
    for group in BINDER.findall(text):
        for var in group.split():
            binders.setdefault(var, f"v{len(binders)}")
    return " ".join("#" if general and tok.isdecimal() else binders.get(tok, SYMBOLS.get(tok, tok))
                    for tok in TOKEN.findall(text))


def features(text):
    words = set()
    for token in normalize(text).split():
        if re.fullmatch(r"v\d+", token):
            continue
        if token[0].isalpha():
            words.update(part.casefold() for part in re.split(r"[._']", token) if len(part) > 1)
        else:
            words.add("op" + token.encode().hex())
    return sorted(words)


def declarations(src):
    text = strip_lean_comments_and_strings(src)
    hits = list(DECL.finditer(text))
    stack, offset, line = [], 0, 1
    for i, match in enumerate(hits):
        kind, name = match.groups()
        line += text.count("\n", offset, match.start())
        offset = match.start()
        if kind in ("namespace", "section"):
            stack.append(name if kind == "namespace" else "")
        elif kind == "end":
            if stack:
                stack.pop()
        elif name and NAME.fullmatch(name):
            body = text[match.end():hits[i+1].start() if i+1 < len(hits) else None]
            # Equation compiler clauses start with a bar on a fresh line.
            parts = re.split(r":=|\n[ \t]*\|(?=\s)", body, maxsplit=1)
            head, proof = parts[0], parts[1] if len(parts) > 1 else ""
            signature = " ".join(head.split())[:1500]
            if not signature:
                continue
            deps = sorted({t for t in TOKEN.findall(proof[:2500])
                           if "." in t or ("_" in t and len(t) >= 4)})[:16]
            yield ".".join(x for x in stack + [name] if x), signature, line, deps


class Index:
    def __init__(self, path, readonly=False):
        if readonly:
            self.db = sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True, timeout=30)
            return
        self.db = sqlite3.connect(path, timeout=30)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, stamp TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS lemmas USING fts5(
          name, conclusion, context, refs, shape, signature UNINDEXED, path UNINDEXED, line UNINDEXED);
        CREATE VIRTUAL TABLE IF NOT EXISTS vocab USING fts5vocab(lemmas, row);
        CREATE TABLE IF NOT EXISTS ranges (path TEXT PRIMARY KEY, first_id INT, last_id INT);
        """)

    def refresh(self, roots):
        """Sync the complete set of source roots, dropping deleted or deselected modules."""
        known = dict(self.db.execute("SELECT * FROM files"))
        files = {}
        for root in roots:
            if not root.is_dir():
                raise ValueError(f"Missing source root {root}")
            for directory, dirs, names in os.walk(root.resolve(), onerror=raise_io):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for file in sorted(names):
                    if file.endswith(".lean"):
                        p = Path(directory, file)
                        st = p.stat()
                        files[str(p)] = str((3, st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino))
        changes = sorted(k for k in known.keys() | files.keys() if known.get(k) != files.get(k))
        with self.db:
            for path in changes:
                row = self.db.execute("SELECT first_id,last_id FROM ranges WHERE path=?", (path,)).fetchone()
                if row:
                    self.db.execute("DELETE FROM lemmas WHERE rowid BETWEEN ? AND ?", row)
                    self.db.execute("DELETE FROM ranges WHERE path=?", (path,))
                self.db.execute("DELETE FROM files WHERE path=?", (path,))
                if path not in files:
                    continue
                src = Path(path).read_text(encoding="utf-8-sig")
                first = None
                for name, sig, line, deps in declarations(src):
                    words = lambda s: " ".join(features(s))
                    key = shape(sig)
                    last = self.db.execute("INSERT INTO lemmas VALUES(?,?,?,?,?,?,?,?)",
                        (name, words(sig.rsplit(":", 1)[-1]), words(sig), " ".join(deps),
                         key, sig, path, line)).lastrowid
                    if first is None:
                        first = last
                if first is not None:
                    self.db.execute("INSERT INTO ranges VALUES(?,?,?)", (path, first, last))
                self.db.execute("INSERT INTO files VALUES(?,?)", (path, files[path]))
        return len(changes)

    def find(self, goal, limit=5, exclude=()):
        if not 1 <= limit <= 50:
            raise ValueError("Expected 1–50 premises")
        goal_words = set(features(goal))
        terms = [shape(goal), *sorted(goal_words)[:32]]
        # One of the three rarest terms must match, preventing broad library scans.
        freqs = self.db.execute("SELECT term FROM vocab WHERE term IN (" +
            ",".join("?" for _ in terms) + ") ORDER BY doc,term LIMIT 3", terms).fetchall()
        if not freqs:
            return []
        terms = [f'"{t[0]}"' for t in freqs]
        query = " OR ".join(terms)
        if len(terms) == 3:
            query = terms[0] + " OR (" + terms[1] + " AND " + terms[2] + ")"
        rows = self.db.execute("""SELECT name,signature,path,line,refs FROM lemmas
            WHERE lemmas MATCH ? ORDER BY bm25(lemmas,2,6,2,1,20), name, path, line LIMIT ?""",
            (query, max(limit * 8, 60) + len(exclude)))
        target = normalize(goal, general=True).split()[:120]
        ranked = []
        rows = list(rows)
        by_name = {name: shape(sig) for name, sig, *_ in rows}
        for i, (name, sig, path, line, deps) in enumerate(rows):
            if name in exclude:
                continue
            shape_tokens = normalize(sig, general=True).split()[:120]
            similarity = SequenceMatcher(None, target, shape_tokens, autojunk=False).ratio()
            overlap = len(goal_words.intersection(features(sig))) / max(1, len(goal_words))
            score = 3 * similarity + overlap + 0.5 / (1 + i)
            # Prefer a lemma over an alias which forwards to that same signature.
            if any(by_name.get(dep) == by_name[name] for dep in deps.split()):
                score -= 0.6
            ranked.append((-score, i, dict(name=name, signature=sig[:280],
                                            source=f"{path}:{line}", references=deps.split()[:4])))
        return [entry for _, _, entry in sorted(ranked)[:limit]]


def shape(text):
    return hashlib.sha256(normalize(text, general=True).encode()).hexdigest()


if __name__ == "__main__":
    import json
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("index", type=Path)
    cli.add_argument("roots", type=Path, nargs="*")
    cli.add_argument("--goal")
    args = cli.parse_args()
    index = Index(args.index)
    if args.roots:
        print("Changed files", index.refresh(args.roots))
    if args.goal:
        print(json.dumps(index.find(args.goal), ensure_ascii=False))
