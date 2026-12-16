import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from draft_lean import Session
from auto_prove import independent
from premises import Index
from proof_search import (History, agent_context, family, open_index, premise_options,
                          batch_refine, introduce_binders, refine, search, sweep)


class Refinement(unittest.TestCase):
    def test_groups_and_context(self):
        hits = [dict(name="Nat.a", signature="A", source="/secret/src.lean", references=["Nat.b", "bad;", "sorry"]),
                dict(name="Nat.c", signature="C", references=[]),
                dict(name="Foo\n#check X", signature="Unknown", references=[])]
        options = premise_options(hits)
        self.assertIn("solve_by_elim [Nat.a, Nat.b]", options)
        self.assertIn("solve_by_elim [Nat.a, Nat.c]", options)
        self.assertNotIn("sorry", str(options))
        context = json.dumps(agent_context("target", hits * 100), ensure_ascii=False)
        self.assertLessEqual(len(context), 1800)
        for term in ["#check", "secret", "bad;"]:
            self.assertNotIn(term, context)

    def test_model_scope_and_feedback(self):
        db = History(":memory:")
        x, y = "(n : Nat) : n + 2 = 2 + n", "(m : Nat) : m + m + 1 = 1 + (m + m)"
        self.assertEqual(family(x), family(y))
        db.record("A", x, [dict(path=[t], status=s, detail="", us=10)
                           for t,s in [("apply Nat.other","closed"), ("omega","failed"),
                                       ("not_allowed","closed")]])
        options = ["omega", "simp", "apply Nat.foo"]
        self.assertEqual(db.rank("A", y, options), ["apply Nat.foo", "simp", "omega"])
        self.assertEqual(db.rank("B", y, options), options)
        db.db.close()

    def test_immutable_index_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.db"
            Index(path).db.close()
            original = path.read_bytes()
            db = open_index(str(path))
            self.assertEqual(db.find("Nat"), [])
            db.db.close()
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(ValueError):
                open_index(path.with_suffix(".absent"))
        with self.assertRaises(ValueError):
            sweep(None, ["example : False"], menus=[["sorry"]])
        with self.assertRaises(ValueError):
            refine(None, ["example : False"], starts=["admit"])

    def test_outer_binder_names_for_induction(self):
        self.assertEqual(introduce_binders("∀ (x y : Nat) (h : ∀ k, f (k+1) = k), ∀ i, P x i"),
                         "intro x y h")
        for text in ("∀ (x : Nat) (x : Nat), True", "∀ (x : (Nat), True",
                     "∀ (x; skip : Nat), True", "∀ {x : Nat}, True", "∀ (x : Nat) → True"):
            self.assertEqual(introduce_binders(text), "intros")

    def test_batched_residuals_are_scattered_to_the_right_goals(self):
        session, db = MagicMock(), MagicMock()
        headers = ["example : True", "example (n : Nat) : n + 0 = n", "example : False"]
        db.find_batch.return_value = [[dict(name="Nat.add_zero", signature="Nat", references=[])], []]
        def answer(text):
            line = next(j for j,s in enumerate(text.splitlines()) if s.startswith("example "))
            return {"diagnostics":[dict(message="ATLAS_PICK 0 0", severity=3,
                                  range={"start":{"line":line+1}})]}
        session.check.side_effect = answer
        results = batch_refine(session, headers, index=lambda: db, heartbeats=9000)
        self.assertEqual(db.find_batch.call_args.args[1], headers[1:])
        self.assertEqual(session.check.call_count, 2)
        self.assertEqual(results[0]["strategy"], "decomposition")
        self.assertEqual(results[1]["proof"], ["apply Nat.add_zero"])
        self.assertIsNone(results[2]["proof"])
        self.assertEqual(results[2]["premise_count"], 0)
        self.assertIn("set_option maxHeartbeats 9000 in", session.check.call_args.args[0])
        self.assertNotIn("set_option", str(results[1]["proof"]))
        with self.assertRaises(ValueError):
            batch_refine(session, headers, index=lambda: db, heartbeats=True)

    def test_batched_skips_index_on_complete_first_pass(self):
        session, lazy_index = MagicMock(), MagicMock()
        session.check.return_value = {"diagnostics":[dict(message="ATLAS_PICK 0 0", severity=3,
                                                      range={"start":{"line":3}})]}
        rows = batch_refine(session, ["example : True"], index=lazy_index)
        self.assertIsNotNone(rows[0]["proof"])
        lazy_index.assert_not_called()

    def test_retrieved_once_per_wave(self):
        db, session = MagicMock(), MagicMock()
        db.find_batch.return_value = [[dict(name="Nat.add_zero", signature="", references=[])]] * 2
        def answer(text):
            return {"diagnostics":[dict(message=f"ATLAS_PICK {i} 0", severity=3,
                     range={"start":{"line":n}}) for i,n in enumerate(
                         j for j,s in enumerate(text.splitlines()) if s.startswith("example "))]}
        session.check.side_effect = answer
        r = refine(session, ["example (a : Nat) : a+0=a"]*2, index=db)
        self.assertEqual(db.find_batch.call_count, 1)
        self.assertEqual(session.check.call_count, 1)
        self.assertTrue(all(x["strategy"] == "composition" and x["retrieval"] == "semantic" for x in r))

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires Lean")
    def test_best_first_and_fresh_recheck(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path/"lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
            (path/"lakefile.toml").write_text('name = "Trial"\n')
            subprocess.run(["lake","update"],cwd=path,check=True)
            session = Session(path, "Trial", timeout=300)
            header = "theorem pair (p q : Prop) (hp : p) (hq : q) : p ∧ q"
            try:
                r = search(session, header, candidates=["skip", "constructor", "assumption"],
                           depth=3, width=2, mode="best_first")
                self.assertEqual(r["proof"], ["constructor", "assumption", "assumption"])
                self.assertEqual(r["strategy"], "best_first")
            finally:
                session.close()
            independent(path, "import Std\n"+header+" := by\n  "+"\n  ".join(r["proof"]),
                        [("pair","∀ p q : Prop, p → q → p ∧ q")])


if __name__ == "__main__":
    unittest.main()
