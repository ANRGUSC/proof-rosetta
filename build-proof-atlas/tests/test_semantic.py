import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from draft_lean import Session
from semantic import (NAME, PRIOR, Analogy, SemanticIndex, Shape, build, compatible, create, read_export,
                      save_model, train, tree_score, usable_queries)


def row(name, ty, refs=(), axioms=()):
    return [name, "Tiny", "thm", name, ty, list(refs), list(refs), list(axioms)]


class SemanticTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / "index.db"
        self.xs = ["∀i", "Sort", "∀tc", "@1", ":LT", "$0", "∀e", "$1",
                   "@3", ":Eq", "$2", "$0", "$0"]
        self.sample = [row("Basic.refl", ["∀e", ":Nat", "@3", ":Eq", ":Nat", "$0", "$0"]),
                       row("Basic.symm", ["∀e", ":Nat", "@3", ":Eq", ":Nat", "$0", "#0"]),
                       row("Demo.foo", self.xs, ["Basic.refl", "Private.nope"])]
        create(self.p, self.sample, {})
        self.index = SemanticIndex(self.p)
        self.addCleanup(self.index.close)

    def test_shape_and_directional_matching(self):
        q = Shape(tuple(self.xs), frozenset())
        self.assertEqual(q.n, 3)
        self.assertEqual(q.head, ":Eq")
        self.assertEqual(q.classes, {":LT"})
        self.assertTrue(compatible(q.conclusion, ["@3", ":Eq", ":Nat", "#3", "#3"]))
        self.assertFalse(compatible(q.conclusion, ["@3", ":Eq", ":Nat", "#3", "#4"]))
        self.assertTrue(compatible(q.conclusion, ["@3", ":Eq", ":Nat", "@1", ":f", "#3", "@1", ":f", "#3"]))
        self.assertEqual(len(self.index.rank(self.xs, limit=1)), 1)
        self.assertEqual(self.index.rank(self.xs)[0]["name"], "Demo.foo")
        self.assertEqual(self.index.rank(self.xs)[0]["references"], ["Basic.refl"])
        hits = self.index.rank(self.xs, exclude=["Basic.refl"])
        self.assertFalse(any("Basic.refl" in h["references"] or h["name"] == "Basic.refl" for h in hits))
        self.assertEqual(self.index.rank(self.xs, exclude=[r[0] for r in self.sample]), [])

    def test_batched_goal_alignment(self):
        outer = self

        class SessionStub:
            def check(self, text):
                outer.assertIn("example (z : Nat)", text)
                outer.assertIn("  intro\n  rosetta_query 1", text)
                return dict(diagnostics=[dict(message="ROSETTA_QUERY 1 " + json.dumps(outer.xs))])

        r = self.index.find_batch(SessionStub(), ["theorem a (z : Nat) : z=z", "example : True → True"],
                                  starts=["", "intro"])
        self.assertEqual(r[0], [])
        self.assertEqual(r[1][0]["name"], "Demo.foo")

        r[1][0]["references"].clear()
        repeated = self.index.find_batch(SessionStub(), ["theorem a (z : Nat) : z=z", "example : True → True"],
                                         starts=["", "intro"])
        self.assertEqual(repeated[1][0]["references"], ["Basic.refl"])
        excluded = self.index.find_batch(SessionStub(), ["theorem a (z : Nat) : z=z", "example : True → True"],
                                         starts=["", "intro"], exclude=["Demo.foo"])
        self.assertNotIn("Demo.foo", [h["name"] for h in excluded[1]])

    def test_analogy_and_numeric_booster(self):
        q = Shape(tuple(self.xs), frozenset())
        votes = Analogy([(Analogy.terms(q), ["Basic.refl", "Basic.symm"]),
                         ([":NoOverlap"], ["Other"])]).vote(q)
        self.assertAlmostEqual(votes["Basic.refl"], 1.)
        self.assertEqual(votes["Basic.refl"], votes["Basic.symm"])
        self.assertNotIn("Other", votes)
        model = {"trees": [[0, 5., -.5, .4], [1, 5., .1, 2.]]}
        self.assertAlmostEqual(tree_score(model, PRIOR), .5)
        self.assertEqual(tree_score(None, PRIOR), 0)

    def test_training_on_separate_data(self):
        with self.assertRaisesRegex(ValueError, "overlaps"):
            list(usable_queries(self.index, self.sample))
        refs = ["Basic.refl", "Outside.Hidden"]
        queries = [row("X", self.xs, refs), row("Y", self.xs[2:], refs), row("Z", self.xs[2:], refs)]
        cases = list(usable_queries(self.index, queries))
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0][-1], ["Basic.refl"])
        a, b = train(self.index, cases), train(self.index, cases)
        self.assertEqual(a, b)
        self.assertNotEqual(a["weights"], list(PRIOR))
        save_model(self.p, a)
        updated = SemanticIndex(self.p)
        self.addCleanup(updated.close)
        self.assertEqual(updated.weights, a["weights"])

    def test_invalid_data_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unapproved"):
            create(self.p.with_suffix(".bad"), [row("Other", self.xs, axioms=["sorryAx"])], {})
        with self.assertRaisesRegex(ValueError, "Unapproved"):
            list(usable_queries(self.index, [row("X", self.xs, axioms=["sorryAx"])]))
        with self.assertRaisesRegex(ValueError, "disjoint"):
            build(self.p.with_suffix(".new"), ["Std"], ["Init"], train_count=5, train_modules=["Init.Data"])
        with self.assertRaises(FileExistsError):
            build(self.p, ["Std"], ["Init"])
        bad = self.p.with_suffix(".txt")
        bad.write_text("ROSETTA_DECL " + json.dumps(self.sample[0]) + "\nROSETTA_END 2 0\n")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            list(read_export(bad))
        self.assertFalse(NAME.fullmatch("Std\n#eval 0"))

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "Set ELAN_TOOLCHAIN for live semantic export")
    def test_lean_roundtrip(self):
        root = self.p.parent
        (root/"lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
        (root/"lakefile.toml").write_text('name = "Tiny"\n')
        subprocess.run(["lake", "update"], cwd=root, check=True)
        path = root/"live.db"
        build(path, ["Std"], ["Init.Data.Int.Pow", "Init.Data.Nat.Basic"], bare=True)
        db = SemanticIndex(path)
        self.addCleanup(db.close)
        session = Session(root, "Search", timeout=300)
        self.addCleanup(session.close)
        queries = ["theorem t (z : Int) : 0 ≤ z ^ 2", "example (w : Int) : LE.le 0 (w ^ 2)",
                   "example (a b : Nat) : a+b=b+a"]
        answers = db.find_batch(session, queries, limit=1)
        self.assertEqual([results[0]["name"] for results in answers],
                         ["Int.sq_nonneg", "Int.sq_nonneg", "Nat.add_comm"])
        diagnostics = session.check(session.previous)["diagnostics"]
        types = [json.loads(d["message"].split(" ", 2)[2]) for d in diagnostics
                 if d["message"].startswith("ROSETTA_QUERY ")]
        self.assertEqual(types[0], types[1])
        xs, axs = db.db.execute("SELECT tokens,axioms FROM semantic_decls WHERE name='Int.sq_nonneg'").fetchone()
        self.assertEqual(types[0], json.loads(xs))
        self.assertTrue(set(json.loads(axs)) <= {"Classical.choice", "propext", "Quot.sound"})


if __name__ == "__main__":
    unittest.main()
