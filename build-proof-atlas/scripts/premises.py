"""Incremental local premise search. Approximate source parsing is never audit evidence."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import sqlite3

from audit_lean import strip_lean_comments_and_strings

TOKEN = re.compile(r"[\w']+(?:\.[\w']+)*|[+*/^≤≥<>=≠∈∉→↔∧∨∀∃∑∏∩∪⁻%-]")
BINDER = re.compile(r"[(\[{∀∃]\s*([\w' ]+?)\s*:")
DECL = re.compile(r"(?m)^[ \t]*(?:@\[[^\n]*?\]\s*)?(?:(?:private|protected|noncomputable)\s+)*"
                  r"(theorem|lemma|def|abbrev|namespace|section|end)\b[ \t]*([\w.']*)")
NAME = re.compile(r"[A-Za-z_\u0080-\uffff][\w']*(?:\.[\w']+)*")


def normalize(text, general=False):
    """Alpha and whitespace insensitive for simple explicit binders. Ranking only."""
    binders = {}
    for group in BINDER.findall(text):
        for var in group.split():
            binders.setdefault(var, f"v{len(binders)}")
    return " ".join("#" if general and tok.isdecimal() else binders.get(tok, tok)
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
            head, _, proof = body.partition(":=")
            signature = " ".join(head.split())[:1500]
            if not signature:
                continue
            deps = sorted({t for t in TOKEN.findall(proof[:2500]) if "." in t})[:16]
            yield ".".join(x for x in stack + [name] if x), signature, line, deps


class Index:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, stamp TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS lemmas USING fts5(
          name, conclusion, context, refs, shape, signature UNINDEXED, path UNINDEXED, line UNINDEXED);
        CREATE TABLE IF NOT EXISTS ranges (path TEXT PRIMARY KEY, first_id INT, last_id INT);
        """)

    def refresh(self, roots):
        """Sync the complete set of source roots, dropping deleted or deselected modules."""
        known = dict(self.db.execute("SELECT * FROM files"))
        files = {}
        for root in roots:
            if not root.is_dir():
                raise ValueError(f"Missing source root {root}")
            for directory, dirs, names in os.walk(root.resolve(), onerror=lambda e: (_ for _ in ()).throw(e)):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for file in sorted(names):
                    if file.endswith(".lean"):
                        p = Path(directory, file)
                        st = p.stat()
                        files[str(p)] = str((st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino))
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
        # Match the whole shape first, then rank rare conclusion/context symbols.
        query = " OR ".join(f'"{w}"' for w in [shape(goal)] + features(goal)[:24])
        rows = self.db.execute("""SELECT name,signature,path,line,refs FROM lemmas
            WHERE lemmas MATCH ? ORDER BY bm25(lemmas,3,6,2,1,20), name, path, line LIMIT ?""",
            (query, limit + len(exclude)))
        return [dict(name=n, signature=s[:280], source=f"{p}:{l}", references=d.split()[:4])
                for n, s, p, l, d in rows if n not in exclude][:limit]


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
