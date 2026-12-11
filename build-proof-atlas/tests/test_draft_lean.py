import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from draft_lean import Session


class DraftChecks(unittest.TestCase):
    def test_input_validation(self):
        with self.assertRaises(ValueError):
            Session(Path.cwd(), "../Statements")
        with self.assertRaises(ValueError):
            Session(Path.cwd(), "Trial").check("", [-1, 3])

    def test_errors_and_outdated_diagnostics(self):
        session = Session(Path.cwd(), "Trial", timeout=0.01)
        session.send = Mock()
        session.messages = queue.Queue()
        session.version, session.diagnostics = 2, None
        session.messages.put(dict(method="textDocument/publishDiagnostics",
                                  params=dict(uri=session.uri, version=1, diagnostics=[])))
        session.messages.put(dict(id=1, error="unsupported"))
        with self.assertRaisesRegex(RuntimeError, "unsupported"):
            session.request("check", {})
        self.assertIsNone(session.diagnostics)
        with self.assertRaises(TimeoutError):
            session.request("check", {})

    def test_incomplete_or_superseded_edit_discards_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = Session(Path(tmp), "Trial")
            session.proc = Mock()
            session.proc.poll.return_value = None
            session.version, session.state = 1, {}
            session.diagnostics = []  # A previous edit succeeded.
            with patch.object(session, "request"), patch.object(session, "close") as close:
                with self.assertRaisesRegex(RuntimeError, "Missing diagnostics"):
                    session.check("invalid")
                close.assert_called_once()

            def change_dependency(method, params):
                session.diagnostics = []
                (session.root / "lean-toolchain").write_text("changed")

            with patch.object(session, "request", change_dependency), patch.object(session, "close") as close:
                with self.assertRaisesRegex(RuntimeError, "Package changed"):
                    session.check("invalid")
                close.assert_called_once()

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "Set ELAN_TOOLCHAIN to run Lean")
    def test_live_edit_goal_and_rebuilt_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
            (root / "lakefile.toml").write_text('name = "demo"\n[[lean_lib]]\nname = "Statements"\n')

            def rebuild(n):
                (root / "Statements.lean").write_text(f"def claim : Prop := ({n} : Nat) = 0\n")
                subprocess.run(["lake", "--no-cache", "build", "Statements"], cwd=root, check=True)

            rebuild(0)
            session = Session(root, "Trial")
            self.assertEqual(session.search("claim")[0]["module"], "Statements")
            prefix = "import Statements\ntheorem trial : claim := by\n  "
            try:
                first = session.check(prefix + "rfl\n", [2, 2])
                self.assertIn("claim", str(first["goal"]))
                self.assertFalse(first["diagnostics"])
                second = session.check(prefix + "exact True.intro\n")
                self.assertEqual(second["version"], 2)
                self.assertTrue(any(d["severity"] == 1 for d in second["diagnostics"]))
                self.assertFalse(session.check(prefix + "exact Eq.refl 0\n")["diagnostics"])
                rebuild(1)
                after = session.check(prefix + "exact Eq.refl 0\n")
                self.assertEqual(after["version"], 1)
                self.assertTrue(any(d["severity"] == 1 for d in after["diagnostics"]))
                self.assertFalse((root / "Trial.lean").exists())
            finally:
                session.close()
