import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import atlas
import audit_lean
from alignment import parse_reading, risks, verbalize
from auto_prove import schedule, independent
from draft_lean import Session, change
from premises import Index, normalize, shape
from proof_search import History, search, sweep, tactics


class Autonomy(unittest.TestCase):
    def test_edit_unicode_and_transaction(self):
        change1 = change("first\n💡xyz", "first\n💡x")
        self.assertEqual(change1["range"]["start"], dict(line=1, character=3))
        self.assertEqual(change1["range"]["end"], dict(line=1, character=5))
        self.assertEqual(change1["text"], "")
        self.assertEqual(change("x\r\n", "x"), dict(text="x"))
        with tempfile.TemporaryDirectory() as tmp:
            session = Session(Path(tmp), "Trial")
            with patch.object(session, "_edit", return_value={}), patch(
                    "draft_lean.snapshot", side_effect=[{}, {"change": 1}]) as snap:
                with self.assertRaisesRegex(RuntimeError, "Package changed"):
                    session.batch([dict(text="a")] * 128)
                self.assertEqual(snap.call_count, 2)

    def test_alpha_index_refresh_and_removal(self):
        a = "(n : Nat) : n + 2 = 2 + n"
        b = "(k : ℕ) : k + 2 = 2 + k"
        self.assertEqual(normalize(a), normalize(b))
        self.assertEqual(shape(a), shape(a.replace("2", "9")))
        self.assertNotEqual(normalize(a), normalize(a.replace("2", "9")))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idx = Index(":memory:")
            file = root/"Demo.lean"
            file.write_text("namespace Demo\n/- theorem fake : False -/\nlemma swap " +
                            a + " := by exact Nat.add_comm _ _\nend Demo\n")
            self.assertEqual(idx.refresh([root]), 1)
            self.assertEqual(idx.refresh([root]), 0)
            hit = idx.find(b)[0]
            self.assertEqual(hit["name"], "Demo.swap")
            self.assertIn("Nat.add_comm", hit["references"])
            self.assertEqual(idx.find(b, exclude=["Demo.swap"]), [])
            file.write_text(file.read_text().replace("swap", "flip"))
            idx.refresh([root])
            self.assertEqual([h["name"] for h in idx.find(b)], ["Demo.flip"])
            file.unlink()
            idx.refresh([root])
            self.assertEqual(idx.find(b), [])

    def test_history_scope_and_cycles(self):
        history = History(":memory:")
        rows = [dict(path=[name], us=12, detail="", status=status)
                for name,status in [("simp","cycle"), ("omega","closed"), ("unknown","closed")]]
        history.record("one", "a = a", rows)
        choices = ["simp","omega"]
        self.assertEqual(history.rank("one", "a = a", choices), list(reversed(choices)))
        self.assertEqual(history.rank("two", "a = a", choices), choices)
        self.assertIn("hammer", tactics("", hammer=True))
        self.assertNotIn("hammer", tactics(""))

    def test_untrusted_attempts_not_accepted(self):
        session = Session(Path.cwd(), "Trial")
        for tactic in ["sorry", "admit", "exact sorryAx _ _", "native_decide", "simp\naxiom t : False"]:
            with self.assertRaises(ValueError):
                search(session, "example : False", candidates=[tactic])

    def test_schedule(self):
        levels, lengths = schedule({"a": set(), "b": set(), "c": {"b"}, "d": {"c","a"}})
        self.assertEqual(levels, [["b","a"],["c"],["d"]])
        self.assertEqual(lengths["b"], 3)
        with self.assertRaises(ValueError):
            schedule({"a": {"b"}})
        with self.assertRaises(ValueError):
            schedule({"a": {"b"}, "b": {"a"}})

    def test_preflight(self):
        prop = "∀ (n : Nat), n > 0 → ∃ m : Nat, n = m + 1"
        self.assertEqual(parse_reading(verbalize(prop)), "∀ (n : Nat), (n > 0) → ∃ m : Nat, n = m + 1")
        self.assertIn("Check existence", risks("There exists x", "∀ x, p x"))
        self.assertIn("Check inclusive upper bound", risks("t \\leq k", "t < k"))
        self.assertTrue(risks("For all x", "∀ x, x/x = 1"))
        with self.assertRaises(ValueError):
            parse_reading("Assume `False`")

    def test_header_cache_uses_fresh_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for file in ("A.lean", "B.lean"):
                (root/file).write_text("import Std")
            stub = dict(errors=[], result=dict(imports=[dict(module="Std")]))
            token = audit_lean._header_rows.set({})
            try:
                with patch.object(audit_lean, "lake_json", side_effect=[[dict(imports=[stub, stub])],
                        [dict(imports=[dict(errors=["bad header"])])]]) as call:
                    audit_lean.import_headers([], ["A.lean", "B.lean"], root, {})
                    self.assertEqual(audit_lean.import_headers([], ["B.lean"], root, {}), {"Std"})
                    self.assertEqual(call.call_count, 1)
                    (root/"B.lean").write_text("import Broken")
                    with self.assertRaisesRegex(ValueError, "could not read"):
                        audit_lean.import_headers([], ["B.lean"], root, {})
            finally:
                audit_lean._header_rows.reset(token)

    def test_unchanged_build_preserves_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"a"
            atlas.atomic(f, b"abc")
            with patch.object(atlas.os, "replace") as replace:
                atlas.atomic(f, b"abc")
                replace.assert_not_called()
                atlas.atomic(f, b"abd")
                replace.assert_called_once()

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "Set ELAN_TOOLCHAIN for live search")
    def test_live_backtracking_and_independent_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
            (root/"lakefile.toml").write_text('name = "Trial"\n')
            subprocess.run(["lake","update"], cwd=root, check=True)
            session = Session(root, "Trial", timeout=300)
            try:
                header = "theorem combine (p q : Prop) (h : p) (g : q) : q ∧ p"
                result = search(session, header, candidates=["skip", "invalidTactic", "constructor", "assumption"],
                                depth=3, width=2, verbose=True)
                self.assertEqual(result["proof"], ["constructor","assumption","assumption"])
                self.assertGreater(result["cycles"], 0)
                self.assertIn("unavailable", {r["status"] for r in result["trace"]})
                failed = search(session, "example (p : Prop) : p", candidates=["apply?"], depth=1)
                self.assertIsNone(failed["proof"])
                wave = sweep(session, [header, "example : False", "example : True"])
                self.assertTrue(wave[0]["proof"])
                self.assertIsNone(wave[1]["proof"])
                self.assertTrue(wave[2]["proof"])
            finally:
                session.close()
            program = "import Std\n" + header + " := by\n  " + "\n  ".join(result["proof"])
            independent(root, program, [("combine", "∀ p q : Prop, p → q → q ∧ p")])
            with self.assertRaises(ValueError):
                independent(root, program, [("combine", "False")])


if __name__ == "__main__":
    unittest.main()
