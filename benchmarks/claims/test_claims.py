"""Run with PYTHONPATH=benchmarks python -m unittest claims.test_claims."""

from collections import Counter
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from . import cases, DATA, records
from . import check


class ClaimTests(unittest.TestCase):
    def test_frozen_inventory(self):
        rows = records()
        self.assertEqual(Counter(r["kind"] for r in rows),
                         {"local": 7, "discrete": 18, "abstract": 4})
        self.assertEqual(Counter(r["name"].split("_")[0] for r in rows),
                         {"markov": 14, "tina": 15})
        self.assertEqual(list(check.readings()), [name for name, _, _ in cases()])
        for name, binders, formula in cases():
            self.assertRegex(name, "^(markov|tina)_[a-z_]+$")
            self.assertNotRegex(binders + formula, r":=|#|\n|\b(sorry|admit|axiom|by)\b")
        for row in rows:
            self.assertEqual(Path(row["source"]).suffix, ".lean")
            self.assertRegex(row["span_sha256"], "^[0-9a-f]{64}$")
            self.assertLessEqual(*row["lines"])

    def test_header_and_reading_tampering(self):
        with tempfile.TemporaryDirectory() as root:
            variant = Path(root) / "changed.json"
            variant.write_bytes(DATA.read_bytes().replace(b"<", "≤".encode(), 1))
            with patch(__package__ + ".DATA", variant):
                with self.assertRaisesRegex(ValueError, "Modified development"):
                    cases()
            variant.write_bytes(check.EXPECTED.read_bytes() + b" ")
            with patch.object(check, "EXPECTED", variant):
                with self.assertRaisesRegex(ValueError, "Modified secondary"):
                    check.readings()

    def test_invalid_source_span(self):
        with patch.object(check.subprocess, "check_output", return_value=b"wrong source"):
            with self.assertRaisesRegex(ValueError, "Source mismatch"):
                check.check_sources("markov", "unused")

    @unittest.skipUnless(shutil.which("lean"), "requires Lean")
    def test_kernel_reads_types(self):
        check.check_types()

    @unittest.skipUnless(shutil.which("lean"), "requires Lean")
    def test_terminal_endpoint_mutation(self):
        # Simulate a mistranslation even if a curator re-locks the new bytes.
        readings = check.readings()
        readings["markov_threshold"] = readings["markov_threshold"].replace("≤ cap", "< cap")
        with patch.object(check, "readings", return_value=readings):
            with self.assertRaises(subprocess.CalledProcessError):
                check.check_types()
