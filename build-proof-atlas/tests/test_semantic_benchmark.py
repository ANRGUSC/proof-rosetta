"""Check the retained development evidence when the benchmarks are installed."""
import json
import os
from pathlib import Path
import sys
import unittest

BENCH = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(BENCH))


@unittest.skipUnless((BENCH/"semantic_retrieval.py").is_file(), "Requires benchmark source tree")
class SemanticEvidence(unittest.TestCase):
    def test_substitute_proofs_do_not_score(self):
        from semantic_retrieval import stats
        s = stats(["a", "b"], ["alt", "b"])
        self.assertEqual(s["recall@5"], .5)
        self.assertEqual(s["precision@5"], .2)
        self.assertEqual(s["complete@5"], 0)
        self.assertEqual(s["mrr@20"], .5)
        self.assertEqual(stats(["a", "b"], ["a", "a"])["recall@5"], .5)

    def test_public_summary(self):
        data = json.loads((BENCH/"results/semantic.json").read_text())
        boosted = json.loads((BENCH/"results/semantic_boost.json").read_text())
        self.assertEqual(boosted["summary"]["all"]["n"], data["dev_n"])
        for public in [data, boosted]:
            self.assertNotIn("rows", public)
            self.assertNotIn("model", public)
        for scores in data["summary"].values():
            self.assertLessEqual(scores["complete@10"], scores["recall@10"])
            self.assertLessEqual(scores["recall@10"], scores["recall@20"])

    @unittest.skipUnless(os.getenv("ROSETTA_RAW_RESULTS"), "run on local unabridged benchmark data")
    def test_frozen_rows_and_summary(self):
        from aggregate import aggregate
        base = Path(os.environ["ROSETTA_RAW_RESULTS"])
        full = [json.loads((base/name).read_bytes()) for name in ("semantic.json","semantic_boost.json")]
        reports = aggregate(*full)
        for report, name in zip(reports, ("semantic.json", "semantic_boost.json")):
            saved = json.loads((BENCH/"results"/name).read_bytes())
            self.assertEqual(saved["summary"], report["summary"])
