"""Exercise the public CLI with the same receipt fixture as author review."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_author_review as fixtures
import semantic_evidence


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.StatementApproval()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.root = self.case.root
        self.path = self.root / "holdouts.json"
        self.report = dict(schema="proof-rosetta.holdouts.v1", id="t",
                           bindings=self.case.packet()["view"]["bindings"],
                           holdouts=dict(total=2, passed=2),
                           mutations=dict(total=4, detected=2, invalid=1),
                           private_tests=["KEEP PRIVATE"])

    def cli(self, *args):
        script = Path(semantic_evidence.__file__).with_name("atlas.py")
        return subprocess.run([sys.executable, script, "evidence", self.root, *args],
                              capture_output=True, text=True)

    def test_export_is_repeatable_and_keeps_approval_separate(self):
        self.case.compare()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        run = self.cli("t")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, self.cli("t").stdout)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        data = json.loads(run.stdout)
        self.assertEqual(data["schema"], "semantic-evidence.v1")
        claim, = data["claims"]
        self.assertEqual(claim["source"], "test (paper.tex:1)")
        self.assertIn("rate 0 > 0", claim["statement"])
        self.assertEqual(hashlib.sha256(claim["statement"].encode()).hexdigest(), claim["statement_sha256"])
        self.assertEqual([e["status"] for e in claim["evidence"]], ["pass", "unknown"])
        self.assertNotIn("holdouts", claim)
        fixtures.review.decide(self.root, "t", self.case.packet()["token"], "approve", "Author")
        self.assertEqual(json.loads(self.cli("t").stdout)["claims"][0]["evidence"][1]["status"], "pass")

    def test_explicit_selection_and_freshness(self):
        (self.root / "lean/T.lean").write_text("def Statement : Prop := True")
        for args in [(), ("t", "t"), ("t",), ("missing",)]:
            run = self.cli(*args)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(run.stdout)
            self.assertNotIn("Traceback", run.stderr)

    def test_holdouts_only_export_counts(self):
        self.path.write_text(json.dumps(self.report))
        run = self.cli("t", "--holdout-report", self.path)
        self.assertEqual(run.returncode, 0, run.stderr)
        claim = json.loads(run.stdout)["claims"][0]
        self.assertNotIn("KEEP PRIVATE", run.stdout)
        for key in ("holdouts", "mutations"):
            self.assertEqual(claim[key], self.report[key])

    def test_reject_mismatched_or_inconsistent_reports(self):
        for update in [dict(bindings={}), dict(id="other"), dict(schema="other"),
                       dict(holdouts=dict(total=True, passed=1)),
                       dict(holdouts=dict(total=2, passed=1)),
                       dict(mutations=dict(total=3, detected=3, invalid=1))]:
            self.path.write_text(json.dumps({**self.report, **update}))
            with self.assertRaises(ValueError):
                semantic_evidence.export(self.root, ["t"], [self.path])
        self.path.write_text(json.dumps(self.report))
        with self.assertRaises(ValueError):
            semantic_evidence.export(self.root, ["t"], [self.path, self.path])

    def test_conditional_and_refuted_are_never_proof_passes(self):
        packet = self.case.packet()
        for update, expected in [({"conditional": True}, "unknown"),
                                 ({"refutation": {"case": "zero"}}, "fail"),
                                 ({"checked": False}, "unknown")]:
            claim = semantic_evidence._claim({**packet, **update}, None)
            self.assertEqual(claim["evidence"][0]["status"], expected)
