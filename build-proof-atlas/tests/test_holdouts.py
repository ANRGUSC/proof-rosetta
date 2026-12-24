"""Run with unittest. ELAN_TOOLCHAIN opts in to the live Gate 1 replay."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import audit_lean
import holdouts as h
from correspondence import project
from correspondence.language import parse


def cases():
    return dict(prefix=["∀ Nat"], cases=[
        dict(args=[3], guard=True, output=True, why="Last admissible input"),
        dict(args=[4], guard=False, output=True, why="Output includes equality"),
    ])


class Holdouts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pkg = self.root / "lean"
        (self.pkg / "Statements").mkdir(parents=True)
        pin = os.getenv("ELAN_TOOLCHAIN") or "leanprover/lean4:v4.36.0"
        (self.pkg / "lean-toolchain").write_text(pin)
        self.file = self.pkg / "Statements" / "Base.lean"
        self.file.write_text("import Std\ndef Base : Prop := ∀ n : Nat, n < 4 → n ≤ 4\n")
        tex = (r"\begin{theorem}\label{base}For $n<4$ natural, $n\le4$."
               r"\end{theorem}")
        (self.root / "paper.tex").write_text(tex)
        self.p = dict(tex=[dict(path="paper.tex", sha256=hashlib.sha256(tex.encode()).hexdigest())],
                      environments=["theorem"], work={"base": dict(summary="DO NOT SHOW")})
        self.save()
        self.packet = h.paper(self.root, "base")[0]
        self.secret = dict(salt="ab"*32, tests=cases())
        self.seal = h.commitment(self.packet, self.secret)
        # Minimal statement receipt for dependency-free tests only.
        receipt = dict(statement_only=True, statements=["Statements"], expected="Base", toolchain=pin,
                       checked_inputs={"Statements/Base.lean": hashlib.sha256(self.file.read_bytes()).hexdigest()},
                       statement=dict(sha256="a"*64, constants=[
                           dict(name="Base", file="Statements/Base.lean", lines=[2, 2])]))
        self.install(receipt)

    def save(self):
        (self.root / "project.json").write_text(json.dumps(self.p))

    def install(self, receipt):
        self.p["work"]["base"].update(status="drafted",
                                     statement_check=project.store_lock(self.root, receipt, "lean"))
        self.save()
        self.frozen = h.freeze(self.root, self.seal)[0]

    def test_blind_packet_and_seal(self):
        self.assertEqual(self.packet, h.paper(self.root, "base")[0])
        self.assertNotIn("DO NOT SHOW", json.dumps(self.packet))
        self.assertNotIn("Base", json.dumps(self.packet))
        self.assertEqual(set(self.seal), {"id", "schema", "paper", "commitment"})
        self.assertNotIn(self.secret["salt"], json.dumps(self.seal))
        self.assertNotIn("args", json.dumps(self.frozen))
        self.assertNotEqual(h.commitment(self.packet, dict(self.secret, salt="ba"*32)), self.seal)
        self.secret["tests"]["cases"][0]["guard"] = False
        with self.assertRaisesRegex(ValueError, "commitment"):
            h.run(self.root, self.frozen, self.secret)

    def test_changed_target_and_paper(self):
        changed = dict(self.frozen, candidate="b"*64)
        with self.assertRaisesRegex(ValueError, "target changed"):
            h.run(self.root, changed, self.secret)
        self.file.write_text("def Base : Prop := True")
        with self.assertRaisesRegex(ValueError, "changed"):
            h.run(self.root, self.frozen, self.secret)
        (self.root / "paper.tex").write_text("rewritten")
        with self.assertRaises(ValueError):
            h.freeze(self.root, self.seal)

    def test_invalid_inputs(self):
        for change in [dict(args=[True]), dict(args=[-1]), dict(args=[]), dict(guard=1),
                       dict(output="False"), dict(why=" "), dict(args=[4]), dict(tactic="sorry")]:
            tests = cases()
            tests["cases"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                h.validate(tests)
        with self.assertRaises(ValueError):
            h.validate(dict(prefix=[], cases=[]))

    def test_witness_and_prefix(self):
        c = parse("∀ n : Int, ∃ k : Int, k = n + 1 ∧ n < k")
        tests = dict(prefix=["∀ Int", "∃ Int"], cases=[
            dict(args=[-1, 0], guard=True, output=True, why="Never interpolate this")])
        h.validate(tests)
        text, _, differences = h.probe(0, c, tests, "Base")
        self.assertIn("_root_.Base = candidate", text)
        self.assertNotIn("Never interpolate", text)
        self.assertFalse(differences)
        tests["prefix"][1] = "∀ Int"
        self.assertEqual(h.probe(0, c, tests)[2][0]["field"], "prefix")
        self.assertIn("output, drop right conjunct", [label for label, _ in h.mutants(c)])

    @patch.object(h.kernel, "replay", return_value=dict(sha256="b"*64))
    def test_failed_baseline_suppresses_mutation_score(self, replay):
        bad = copy.deepcopy(self.secret)
        bad["tests"]["cases"][0]["guard"] = False
        frozen = h.freeze(self.root, h.commitment(self.packet, bad))[0]
        result = h.run(self.root, frozen, bad)
        self.assertEqual(result["holdouts"], dict(total=2, passed=1))
        self.assertEqual(result["mutations"], dict(total=0, detected=0, invalid=0))
        self.assertEqual(replay.call_count, 1)

    def test_mutations_preserve_the_readable_contract(self):
        for expr in ["∀ n : Nat, (n = 1 → n < 3) ∧ n = 0",
                     "∀ n : Int, n ^ 128 ≤ 999999999999999999999999"]:
            for _, mutant in h.mutants(parse(expr)):
                reading = parse(mutant.lean())
                self.assertEqual(reading.prefix, mutant.prefix)
                self.assertEqual(reading.guards, mutant.guards)
                self.assertEqual(reading.output, mutant.output)

    def test_invalid_mutant_never_detected(self):
        def check(text, checks, pkg):
            if "namespace HeldOut1\n" in text:
                raise h.kernel.Rejection("rejected mutant")
            return dict(sha256="b"*64)

        with patch.object(h.kernel, "replay", side_effect=check):
            result = h.run(self.root, self.frozen, self.secret)
        self.assertEqual(result["mutations"], dict(total=6, detected=4, invalid=1))
        self.assertEqual(result["results"][0]["status"], "invalid")
        self.assertEqual(result["results"][-1]["status"], "survived")
        with patch.object(h.kernel, "replay", side_effect=h.kernel.Rejection("bad baseline")):
            with self.assertRaises(h.kernel.Rejection):
                h.run(self.root, self.frozen, self.secret)

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires installed Lean and Lake")
    def test_live_cli(self):
        def cli(*args, save=None):
            out = subprocess.check_output([sys.executable, SCRIPTS / "holdouts.py", *args],
                                          cwd=self.root)
            if save:
                (self.root / save).write_bytes(out)
            return json.loads(out)

        cli("packet", ".", "base", save="paper.json")
        (self.root / "tests.json").write_text(json.dumps(cases()))
        cli("seal", "paper.json", "tests.json", "private.json", save="seal.json")
        (self.pkg / "lakefile.toml").write_text('name = "Test"\n[[lean_lib]]\nname = "Statements"\n')
        subprocess.run(["lake", "update"], cwd=self.pkg, check=True)
        (self.pkg / "Lock.lean").write_text("import Statements.Base\n")
        receipt, = audit_lean.audit_batch(self.pkg, [dict(contract="Lock.lean", expected="Base",
            statement_only=True, statements=["Statements"], target=["Statements.Base"])])
        self.install(receipt)
        cli("freeze", ".", "seal.json", save="frozen.json")
        report = cli("run", ".", "frozen.json", "private.json")
        self.assertEqual(report["holdouts"], dict(total=2, passed=2))
        self.assertEqual(report["mutations"], dict(total=6, detected=5, invalid=0))
        self.assertEqual(report["bindings"]["statement"], receipt["statement"]["sha256"])


if __name__ == "__main__":
    unittest.main()
