"""Offline Lean expression search. No result from this module is verification evidence."""
import argparse
from collections import Counter, defaultdict, OrderedDict
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from hashlib import blake2s, sha256
from heapq import nsmallest
import json
import math
import os
from pathlib import Path
import random
import re
import sqlite3
import subprocess
from struct import Struct
import tempfile
import time

from premises import features

BASE = Path(__file__).resolve().parent
HELPER = (BASE / "Semantic.lean").read_text(encoding="utf-8")
NAME = re.compile(r"[A-Za-z_\u0080-\uffff][\w']*(?:\.[\w']+)*")
GENERATED = re.compile(r"(?:^|\.)(?:match_\d+|proof_\d+|eq_\d+|eq_def|_.*)(?:\.|$)")
FORMAT = 1
FEATURES = ("key", "target", "head", "const_recall", "const_precision", "edges",
            "hypotheses", "compatible", "length", "same_class", "occurrences",
            "graph", "lexical", "lemma", "part", "operator", "binder_gap")
FLOATS = Struct("<" + "f" * len(FEATURES))
PRIOR = (9., 5., .8, 2., 1., 2., 1., 1.5, .4, .4, .25, .7, .6, 1., 1., .8, .4)


def key(x):
    return blake2s(str(x).encode(), digest_size=10).hexdigest()


def arity(t):
    if t.startswith("@"):
        return 1 + int(t[1:])
    if t.startswith(("λ", "∀")):
        return 2
    return 3 if t == "let" else int(t.startswith("."))


def boundary(xs, i):
    need = 1
    while need:
        need += arity(xs[i]) - 1
        i += 1
    return i


def skeleton(ts):
    return tuple("$" if t.startswith("$") else t for t in ts)


def head(ts):
    return ts[int(ts[0].startswith("@"))]


@dataclass
class Shape:
    """Preserve binder sharing in the exact key, remove it in the coarse discrimination path."""
    tokens: tuple
    words: frozenset

    def __post_init__(self):
        xs = self.tokens
        hyps, classes, binders = set(), set(), []
        i = 0
        while xs[i].startswith("∀"):
            j = boundary(xs, i+1)
            hyp = xs[i+1:j]
            hyps.add(skeleton(hyp))
            if xs[i] == "∀tc":
                classes.add(head(hyp))
            binders.append(xs[i])
            i = j
        self.hyps, self.classes, self.n = hyps, classes, len(binders)
        self.conclusion = xs[i:]
        self.target = skeleton(self.conclusion)
        self.head = head(self.target)
        self.consts = {x for x in xs if x.startswith(":")}
        self.edges, self.parts, self.ops = set(), set(), set()
        # Traverse applications without constructing a second expression tree.
        stack = []
        for pos, token in enumerate(xs):
            parent = stack[-1][0] if stack else ""
            if stack:
                stack[-1][1] -= 1
            a = arity(token)
            if token.startswith("@"):
                op = xs[pos+1]
                self.ops.add(op)
                if parent:
                    self.edges.add((parent, op))
                stack.append([op, a, pos])
            elif a:
                stack.append([token, a, pos])
            while stack and not stack[-1][1]:
                _, _, start = stack.pop()
                if pos - start <= 80:
                    self.parts.add(skeleton(xs[start:pos+1]))
        if stack:
            raise ValueError("truncated Lean expression")

    def terms(self):
        yield "k" + key(self.tokens)
        yield "t" + key(self.target)
        yield "h" + key(self.head)
        for pref, values in (("c", self.consts), ("e", self.edges), ("p", self.parts), ("w", self.words)):
            for v in sorted(values):
                yield pref + key(v)


def overlap(x, y):
    return len(x & y) / max(1, len(x | y))


def compatible(pattern, target):
    """Syntactic specialization of pattern variables. A ranking signal only."""
    i = j = 0
    subst = {}
    while i < len(pattern) and j < len(target):
        term = pattern[i]
        if term.startswith("$"):
            stop = boundary(target, j)
            value = target[j:stop]
            if subst.setdefault(term, value) != value:
                return False
            j = stop
        elif term == target[j]:
            j += 1
        else:
            return False
        i += 1
    return i == len(pattern) and j == len(target)


def vector(q, d, uses, graph, kind):
    common = len(q.consts & d.consts)
    return (int(d.tokens == q.tokens), int(d.target == q.target), int(d.head == q.head),
            common / max(1, len(q.consts)), common / max(1, len(d.consts)),
            overlap(q.edges, d.edges), overlap(q.hyps, d.hyps),
            int(compatible(d.conclusion, q.conclusion)), min(len(q.tokens), len(d.tokens)) /
            max(len(q.tokens), len(d.tokens)), overlap(q.classes, d.classes),
            math.log1p(uses) / 4, math.log1p(graph), overlap(q.words, d.words),
            int(kind == "thm"), float(d.target in q.parts or d.target in q.hyps),
            overlap(q.ops, d.ops), 1 / (1 + abs(d.n-q.n)))


def dot(weights, v):
    return sum(a*b for a, b in zip(weights, v))


def export(output, imports, modules, bare=False, jobs=2, timeout=1800, *, train_modules=(), forbidden=()):
    if not imports or not modules or not all(NAME.fullmatch(n) for n in [*imports, *modules, *train_modules, *forbidden]):
        raise ValueError("Expected imported module names and module prefixes")
    text = "import Lean.Elab.Tactic.Basic\nimport Lean.Util.CollectAxioms\n"
    text += "".join("import " + n + "\n" for n in imports)
    fields = dict(MODULES=[*modules, *train_modules], DICTIONARY=modules,
                  TRAIN=train_modules, FORBIDDEN=forbidden)
    template = (BASE/"SemanticExport.lean").read_text(encoding="utf-8")
    text += HELPER + "\n" + re.sub(r"#\[([A-Z]+)\]", lambda m:
        "#[" + ", ".join("`" + n for n in fields[m[1]]) + "]", template)
    cmd = ([] if bare else ["lake", "env"]) + ["lean"]
    env = dict(os.environ, ROSETTA_OUTPUT=str(output.resolve()), GIT_ALLOW_PROTOCOL="file",
               MATHLIB_NO_CACHE_ON_UPDATE="1")
    version = subprocess.check_output([*cmd, "--version"], env=env, timeout=60, text=True).strip()
    subprocess.run([*cmd, f"-j{jobs}", "--stdin"], input=text, text=True, encoding="utf-8",
                   env=env, check=True, timeout=timeout)
    return dict(lean=version, imports=imports, modules=modules, forbidden=forbidden,
                exporter=sha256(text.encode()).hexdigest())


def read_export(path):
    count = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("ROSETTA_END "):
                _, n, skipped = line.split()
                if count == int(n) and not f.read(1):
                    return
                break
            if not line.startswith("ROSETTA_DECL "):
                break
            row = json.loads(line[13:])
            count += 1
            name, module, kind, sig, xs, refs, deps, axs = row
            if NAME.fullmatch(name) and not GENERATED.search(name):
                yield row
    raise ValueError("Incomplete semantic export")


def create(path, rows, metadata):
    """Populate a fresh DB. Never include withheld rows, even in graph counts or IDF."""
    if path.exists():
        raise FileExistsError(path)
    db = sqlite3.connect(path)
    count, digest, uses = 0, sha256(), Counter()
    try:
        db.executescript("""
        CREATE TABLE semantic_meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE semantic_decls (name TEXT PRIMARY KEY, module TEXT, kind TEXT,
          sig TEXT, tokens TEXT, refs TEXT, deps TEXT, axioms TEXT, uses INTEGER, fingerprint TEXT);
        CREATE VIRTUAL TABLE semantic_fts USING fts5(terms, content='');
        CREATE VIRTUAL TABLE semantic_vocab USING fts5vocab(semantic_fts, row);
        """)
        with db:
            for row in rows:
                name, module, kind, sig, xs, refs, deps, axs = row
                if not set(axs) <= {"propext", "Classical.choice", "Quot.sound"}:
                    raise ValueError(f"Unapproved training premise {name}")
                d = Shape(tuple(xs), frozenset(features(sig)))
                digest.update(json.dumps(row, ensure_ascii=False).encode() + b"\n")
                uses.update(refs)
                idx = db.execute("INSERT INTO semantic_decls VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (name, module, kind, sig, *map(json.dumps, (xs, refs, deps, axs)), 0,
                     key(d.tokens))).lastrowid
                db.execute("INSERT INTO semantic_fts(rowid,terms) VALUES(?,?)",
                           (idx, " ".join(d.terms())))
                count += 1
            if not count:
                raise ValueError("No usable declarations in selected modules")
            db.executemany("UPDATE semantic_decls SET uses=? WHERE name=?",
                           [(k, n) for n, k in sorted(uses.items())])
            db.execute("CREATE INDEX by_fingerprint ON semantic_decls(fingerprint)")
            db.execute("INSERT INTO semantic_fts(semantic_fts) VALUES('optimize')")
            db.execute("CREATE TABLE semantic_freq(term TEXT PRIMARY KEY, doc INTEGER)")
            db.execute("INSERT INTO semantic_freq SELECT term,doc FROM semantic_vocab")
            manifest = dict(metadata, format=FORMAT, count=count, digest=digest.hexdigest())
            db.executemany("INSERT INTO semantic_meta VALUES (?,?)",
                           [(k, json.dumps(v)) for k, v in manifest.items()])
        return manifest
    finally:
        db.close()


@lru_cache(maxsize=4096)
def parsed(tokens, sig):
    return Shape(tuple(json.loads(tokens)), frozenset(features(sig)))


class Analogy:
    """Sparse operator/type overlap across training statements, voting for entire lemma groups."""
    def __init__(self, examples):
        self.rows = examples
        self.postings = defaultdict(list)
        for i, (terms, _) in enumerate(self.rows):
            for t in terms:
                self.postings[t].append(i)
        self.mass = [sum(self.idf(t) for t in ts) for ts, _ in self.rows]

    @staticmethod
    def terms(q):
        return sorted(q.consts | {"op"+v for v in q.ops} | {"edge"+key(v) for v in q.edges})

    def idf(self, term):
        return math.log((len(self.rows)+2)/(len(self.postings.get(term, ()))+1))

    def vote(self, q):
        scores = Counter()
        terms = self.terms(q)
        total = sum(self.idf(t) for t in terms)
        for term in terms:
            weight = self.idf(term)
            for i in self.postings.get(term, ()):
                scores[i] += weight
        # Weighted Jaccard downweights ubiquitous typeclass and equality constants.
        ranked = sorted(((-v / (total+self.mass[i]-v), i) for i, v in scores.items()))
        votes = Counter()
        for score, i in ranked[:8]:
            for name in self.rows[i][1]:
                votes[name] -= score
        return votes


class SemanticIndex:
    def __init__(self, path):
        self.path = Path(path)
        self.db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        self.meta = {k: json.loads(v) for k, v in self.db.execute("SELECT * FROM semantic_meta")}
        if self.meta["format"] != FORMAT:
            raise ValueError("Rebuild the semantic index")
        self.weights = self.meta.get("weights", PRIOR)
        self.booster = self.meta.get("booster")
        self.analogy = Analogy(self.meta.get("analogues", []))
        self.live_cache = OrderedDict()

    def close(self):
        self.db.close()

    def find_live(self, session, header, imports="import Std", context="", start="", limit=5, exclude=()):
        return self.find_batch(session, [header], imports, context, [start], limit, exclude)[0]

    def find_batch(self, session, headers, imports="import Std", context="", starts=None, limit=5, exclude=()):
        """Elaborate the actual open goals including local hypotheses, in one draft edit."""
        starts = starts if starts is not None else [""] * len(headers)
        if not 1 <= len(headers) <= 128 or len(starts) != len(headers):
            raise ValueError("Expected 1–128 headers and matching starts")
        text = f"import Lean.Elab.Tactic.Basic\n{imports}\n{HELPER}\n{context}\n"
        for i, (hdr, start) in enumerate(zip(headers, starts)):
            ex = re.sub(r"^(?:lemma|theorem)\s+[\w.']+\s*", "example ", hdr.strip())
            if not ex.startswith("example "):
                raise ValueError("Expected a simple theorem or example header")
            text += ex + " := by\n" + (f"  {start}\n" if start else "") + f"  rosetta_query {i}\n"
        results = [[] for _ in headers]
        blocked = frozenset(exclude)
        for d in session.check(text)["diagnostics"]:
            m = re.fullmatch(r"ROSETTA_QUERY (\d+) (\[.*\])", d["message"].strip())
            if m:
                i = int(m[1])
                xs = json.loads(m[2])
                if i < len(headers) and 0 < len(xs) <= 2048:
                    sig = re.sub(r"^(?:theorem|lemma)\s+\S+\s*", "", headers[i].strip())
                    # Cache only suggestions from this immutable dictionary. Re-elaborate the
                    # goal and recheck all proofs even on a hit. Lexical features may differ.
                    request = (tuple(xs), tuple(features(sig)), limit, blocked)
                    if request not in self.live_cache:
                        self.live_cache[request] = self.rank(xs, sig, limit, blocked)
                        if len(self.live_cache) > 64:
                            self.live_cache.popitem(last=False)
                    self.live_cache.move_to_end(request)
                    results[i] = deepcopy(self.live_cache[request])
        return results

    def _candidates(self, q, words, allowed, size):
        terms = list(q.terms()) if q else ["w" + key(w) for w in sorted(words)]
        if not terms:
            return []
        terms = terms[:400]
        slots = ",".join("?" for _ in terms)
        freq = list(self.db.execute(f"""SELECT term, doc FROM semantic_freq WHERE term IN ({slots})
                                        ORDER BY doc,term""", terms))
        top = [t for t, n in freq if t[0] != "w"][:12] + [t for t, n in freq if t[0] == "w"][:5]
        if not top:
            return []
        rows = self.db.execute("""SELECT name, module, kind, sig, tokens, refs, uses
            FROM (SELECT rowid AS id,rank AS score FROM semantic_fts WHERE semantic_fts MATCH ?
                  ORDER BY rank LIMIT ?) m JOIN semantic_decls d ON d.rowid=m.id
            ORDER BY score,name""", (" OR ".join(top), size))
        return [r for r in rows if allowed(r[0])]

    def vectors(self, q, exclude=(), graph=True, size=80, votes=None):
        forbidden = set(exclude)
        allowed = lambda name: name not in forbidden
        rows = self._candidates(q, q.words, allowed, size + min(40, len(forbidden)))
        counts = Counter()
        if graph:
            for row in rows[:12]:
                counts.update(n for n in json.loads(row[5]) if allowed(n))
            extra = sorted(counts, key=lambda n: (-counts[n], n))[:36]
            if votes:
                extra.extend(n for n, _ in votes.most_common(16) if allowed(n))
            if extra:
                slots = ",".join("?" for _ in extra)
                rows.extend(self.db.execute(f"""SELECT name,module,kind,sig,tokens,refs,uses
                    FROM semantic_decls WHERE name IN ({slots})""", extra))
        result = {}
        for name, module, kind, sig, tokens, refs, uses in rows:
            if name in result:
                continue
            d = parsed(tokens, sig)
            v = vector(q, d, uses if graph else 0, counts[name], kind)
            result[name] = (v, module, sig, [n for n in json.loads(refs) if allowed(n)])
        return result

    def _hits(self, rows, limit):
        if not 1 <= limit <= 50:
            raise ValueError("Expected 1–50 premises")
        ranked = sorted(rows, key=lambda x: (-x[0], x[1]))[:limit]
        # Never introduce a dependency from an omitted module in grouped retrieval.
        group = sorted({n for *_, refs in ranked for n in refs})[:800]
        if group:
            slots = ",".join("?" for _ in group)
            names = {r[0] for r in self.db.execute(
                f"SELECT name FROM semantic_decls WHERE name IN ({slots})", group)}
        else:
            names = set()
        return [dict(name=name, signature=sig[:280], source=mod,
                     references=[n for n in refs if n in names][:6])
                for _, name, mod, sig, refs in ranked]

    def rank(self, tokens, signature="", limit=5, exclude=(), *, graph=True, weights=None, transfer=None):
        q = Shape(tuple(tokens), frozenset(features(signature)))
        if transfer is None:
            transfer = self.meta.get("transfer", False)
        votes = self.analogy.vote(q) if graph and transfer else Counter()
        rows = [(dot(weights or self.weights, v) + tree_score(self.booster, v) + 2 * math.log1p(votes[name]), name, mod, sig, refs)
                for name, (v, mod, sig, refs) in self.vectors(q, exclude, graph, votes=votes).items()]
        return self._hits(rows, limit)

    def find(self, goal, limit=5, exclude=()):
        """Text-only fallback. Use find_live when an elaborated query is available."""
        words, blocked = set(features(goal)), set(exclude)
        rows = self._candidates(None, words, lambda n: n not in blocked, 100)
        return self._hits([(overlap(words, parsed(xs, sig).words) + (kind == "thm") * .1,
                            n, mod, sig, [r for r in json.loads(refs) if r not in blocked])
                           for n, mod, kind, sig, xs, refs, _ in rows], limit)


def usable_queries(index, rows, exclude_keys=()):
    """De-duplicate targets, keep direct public theorem references inside the dictionary."""
    known = set()
    candidates = set()
    seen = set(exclude_keys)
    for name, kind, fp in index.db.execute("SELECT name,kind,fingerprint FROM semantic_decls"):
        known.add(name)
        seen.add(fp)
        if kind == "thm":
            candidates.add(name)
    for name, mod, kind, sig, xs, refs, _, axs in rows:
        if not set(axs) <= {"propext", "Classical.choice", "Quot.sound"}:
            raise ValueError(f"Unapproved supervision theorem {name}")
        if name in known:
            raise ValueError(f"Supervision overlaps retrieval dictionary at {name}")
        labels = candidates.intersection(refs)
        fp = key(tuple(xs))
        if kind == "thm" and labels and fp not in seen:
            seen.add(fp)
            yield (name, mod, sig, xs, sorted(labels))


def train(index, queries, seed=341, sampling="mixed", transfer=False):
    """Fit a pairwise logistic residual on top of the structural prior, using a fixed shortlist."""
    if sampling not in ("mixed", "hard", "random"):
        raise ValueError("Unknown negative sampling strategy")
    analogues = []
    rng = random.Random(seed)
    pairs, names, missed, partial = [], [], 0, 0
    for name, mod, sig, xs, true in queries:
        q = Shape(tuple(xs), frozenset(features(sig)))
        rows = index.vectors(q)
        analogues.append((Analogy.terms(q), true))
        labels = set(true)
        positives = [rows[n][0] for n in sorted(labels) if n in rows]
        negatives = [rows[n][0] for n in sorted(rows) if n not in labels]
        names.append((name, mod, key(tuple(xs)), true))
        if not positives or not negatives:
            missed += 1
            continue
        partial += len(positives) < len(labels)
        if sampling == "hard":
            negatives.sort(key=lambda v: -dot(PRIOR, v))
        else:
            rng.shuffle(negatives)
            if sampling == "mixed":
                # One hard negative, five sampled distractors. Hard-only comparisons
                # systematically punish good analogues with different proof routes.
                best = max(range(len(negatives)), key=lambda i: dot(PRIOR, negatives[i]))
                negatives.insert(0, negatives.pop(best))
        for pos in positives:
            for neg in negatives[:6]:
                pairs.append(tuple(x-y for x, y in zip(pos, neg)))
    if not pairs:
        raise ValueError("No positive/negative training pairs. Check imports and module filters")
    w = list(PRIOR)
    for epoch in range(10):
        rng.shuffle(pairs)
        lr = .15 / math.sqrt(1+epoch)
        for diff in pairs:
            step = 1 / (1 + math.exp(min(40, dot(w, diff))))
            for i, x in enumerate(diff):
                w[i] += lr * (step*x - .004*(w[i]-PRIOR[i]))
                if sampling == "mixed":
                    w[i] = max(.25*PRIOR[i], w[i])
    return dict(weights=w, seed=seed, pairs=len(pairs), missed=missed, partial=partial,
                targets=names, sampling=sampling, features=FEATURES, analogues=analogues, transfer=transfer)


def fit_booster(index, queries, seed=341):
    """Optional pointwise residual model. Persist shallow numeric trees, never a Python pickle."""
    from sklearn import __version__
    from sklearn.ensemble import GradientBoostingClassifier
    x, y = [], []
    for _, _, sig, xs, true in queries:
        q = Shape(tuple(xs), frozenset(features(sig)))
        for n, (features_, *_) in index.vectors(q).items():
            x.append(features_)
            y.append(int(n in true))
    if not y or not 0 < sum(y) < len(y):
        raise ValueError("Both positive and negative candidates are required")
    model = GradientBoostingClassifier(n_estimators=32, max_depth=3, min_samples_leaf=32,
                                       learning_rate=.1, random_state=seed)
    model.fit(x, y, sample_weight=[25 if v else 1 for v in y])

    def export_tree(tree, i=0):
        if tree.children_left[i] == -1:
            return float(tree.value[i][0][0])*model.learning_rate
        return [int(tree.feature[i]), float(tree.threshold[i]),
                export_tree(tree, tree.children_left[i]), export_tree(tree, tree.children_right[i])]

    return dict(trees=[export_tree(row[0].tree_) for row in model.estimators_],
                rows=len(x), positives=sum(y), sklearn=__version__, seed=seed)


def tree_score(model, v):
    """Sum residual logits. The intercept is constant across candidates."""
    if not model:
        return 0
    # sklearn evaluates the split against a single-precision input.
    x = FLOATS.unpack(FLOATS.pack(*v))
    score = 0.
    for node in model["trees"]:
        while isinstance(node, list):
            node = node[2] if x[node[0]] <= node[1] else node[3]
        score += node
    return score


def contains(prefixes, module):
    return any(module == p or module.startswith(p+".") for p in prefixes)


def build(index, imports, modules, *, train_modules=(), train_count=0,
          bare=False, jobs=2, timeout=1800, transfer=False, boost=False, forbidden=()):
    """Publish atomically only after a complete Lean run and a successful optional fit."""
    if index.exists():
        raise FileExistsError(f"Choose a new index path: {index}")
    if (transfer or boost) and not train_count:
        raise ValueError("Transfer and boosting require --train and --train-modules")
    if bool(train_modules) != bool(train_count) or train_count < 0:
        raise ValueError("Supply both --train N and --train-modules ... or neither")
    if any(contains(modules, m) for m in train_modules) or any(contains(train_modules, m) for m in modules):
        raise ValueError("Training and retrieval module prefixes must be disjoint")
    with tempfile.TemporaryDirectory(dir=index.parent) as temp:
        raw, path = Path(temp)/"export.jsonl", Path(temp)/"index.sqlite"
        started = time.monotonic()
        manifest = export(raw, imports, modules, bare, jobs, timeout,
                          train_modules=train_modules, forbidden=forbidden)
        manifest.update(dictionary=modules, train_modules=train_modules,
                        export_s=time.monotonic()-started)
        then = time.monotonic()
        rows = (r for r in read_export(raw) if contains(modules, r[1]))
        info = create(path, rows, manifest)
        report = dict(info, indexing_s=time.monotonic()-then)
        if train_count:
            then = time.monotonic()
            db = SemanticIndex(path)
            try:
                rows = (r for r in read_export(raw) if contains(train_modules, r[1]))
                examples = nsmallest(train_count, usable_queries(db, rows), key=lambda q: key(q[0]))
                model = train(db, examples, transfer=transfer)
                if boost:
                    model["booster"] = fit_booster(db, examples)
            finally:
                db.close()
            save_model(path, model)
            report.update(training_s=time.monotonic()-then, training_targets=len(examples),
                          training_pairs=model["pairs"], missed=model["missed"])
        path.rename(index)
        return dict(report, bytes=index.stat().st_size)


def save_model(path, model):
    db = sqlite3.connect(path)
    try:
        with db:
            db.executemany("INSERT INTO semantic_meta VALUES (?,?)",
                           [(k, json.dumps(v)) for k, v in model.items()])
    finally:
        db.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build")
    make.add_argument("index", type=Path)
    make.add_argument("--imports", nargs="+", default=["Std"])
    make.add_argument("--forbid-modules", nargs="+", default=[])
    make.add_argument("--modules", nargs="+", default=["Init", "Std"])
    make.add_argument("--train-modules", nargs="+", default=[])
    make.add_argument("--train", type=int, default=0)
    make.add_argument("--boost", action="store_true", help="Fit optional scikit-learn residual trees")
    make.add_argument("--transfer", action="store_true", help="Add analogy votes from training declarations")
    make.add_argument("--bare", action="store_true", help="Use lean directly outside a Lake package")
    make.add_argument("--jobs", type=int, default=2)
    make.add_argument("--timeout", type=int, default=1800)
    query = sub.add_parser("find")
    query.add_argument("index", type=Path)
    query.add_argument("goal")
    query.add_argument("--limit", type=int, default=5)
    args = cli.parse_args()
    if args.command == "build":
        print(json.dumps(build(args.index, args.imports, args.modules, train_modules=args.train_modules,
                               train_count=args.train, transfer=args.transfer, boost=args.boost,
                               forbidden=args.forbid_modules, jobs=args.jobs, bare=args.bare, timeout=args.timeout)))
    else:
        print(json.dumps(SemanticIndex(args.index).find(args.goal, args.limit), ensure_ascii=False))
