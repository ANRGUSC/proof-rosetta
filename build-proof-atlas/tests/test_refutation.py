import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import atlas
import audit_lean
import verify_ci


@unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "Set ELAN_TOOLCHAIN to run Lean")
class Refutation(unittest.TestCase):
    def test_strict_negation_of_locked_statement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
            (root / "lakefile.toml").write_text('name = "demo"\n[[lean_lib]]\nname = "Statements"\n'
                                                '[[lean_lib]]\nname = "Proofs"\n')
            (root / "Statements.lean").write_text("def Claim : Prop := (0 : Nat) = 1\n")
            (root / "Gate.lean").write_text("import Statements\n")
            (root / "Contract.lean").write_text("import Proofs\n")
            proof = root / "Proofs.lean"
            proof.write_text("import Statements\ntheorem counter : ¬ Claim := by unfold Claim; decide\n"
                             "theorem unrelated : True := trivial\n", encoding="utf-8")
            subprocess.run(["lake", "update"], cwd=root, check=True)
            gate, = audit_lean.audit_batch(root, [dict(contract="Gate.lean", expected="Claim",
                                                      statement_only=True, statements=["Statements.lean"])])
            lock = root / "gate.json"
            lock.write_text(json.dumps(gate))
            spec = dict(contract="Contract.lean", expected="Claim", target=["Proofs"],
                        statements=["Statements.lean"], declaration="counter", refute=lock)
            receipt, = audit_lean.audit_batch(root, [spec])
            self.assertEqual(receipt["refutation"], gate["statement"]["sha256"])
            self.assertFalse(audit_lean.receipt_policy_matches(receipt, {}))
            with self.assertRaisesRegex(ValueError, "contract check"):
                audit_lean.audit_batch(root, [dict(spec, declaration="unrelated")])
            with self.assertRaisesRegex(ValueError, "without assumptions"):
                audit_lean.audit_batch(root, [dict(spec, assumes=["Claim"])])
            with self.assertRaisesRegex(ValueError, "contract check"):
                audit_lean.audit_batch(root, [dict(spec, refute=None)])
            (root / "negative.json").write_text(json.dumps(receipt))
            work = dict(status="refuted", statement_check=dict(package=".", expected="Claim", audit="gate.json"),
                        refutation=dict(audit="negative.json", case="Zero differs from one."))
            project = dict(work={"c": work})
            records = verify_ci.recheck_refutations(root, project, offline=True)
            self.assertEqual(records["c"]["statement_sha256"], receipt["refutation"])
            self.assertFalse(verify_ci._collect_packages(root, project, "standard"))
            proof.write_text("import Statements\naxiom ExternalCited.bad : ¬ Claim\n"
                             "theorem counter : ¬ Claim := ExternalCited.bad\n", encoding="utf-8")
            policy = dict(external_axiom_mode="cited", external_axioms={"ExternalCited.bad": "Source"})
            with self.assertRaisesRegex(ValueError, "additional axioms"):
                audit_lean.audit_batch(root, [dict(spec, project_policy=policy)])
            with self.assertRaisesRegex(ValueError, "input changed"):
                atlas.current_refutation(root, "c", work, gate)
