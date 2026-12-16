"""No Lean needed except the opt-in integration test."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import run
import review
from report import by_arm, paired, scored
from worker import public_input, safe, usage


def pilot():
    return json.loads((Path(__file__).with_name("pilot.json")).read_text())


def job(track="proof"):
    suite = pilot()
    for case in suite["cases"]:
        case["family"] = "prior-projects"
    return next(j for j in run.jobs(dict(suite=suite)) if j["track"] == track)


class Protocol(unittest.TestCase):
    def test_projection(self):
        for track in run.TRACKS:
            j = job(track)
            c = j["case"]["claims"][0]
            c.update(reference="REFERENCE", manuscript="MANUSCRIPT", candidate="CANDIDATE",
                     matches=False, discrepancy="LABEL", extra="PRIVATE")
            text = json.dumps(public_input(j))
            self.assertEqual("REFERENCE" in text, track == "proof")
            self.assertEqual("MANUSCRIPT" in text, track != "proof")
            self.assertEqual("CANDIDATE" in text, track == "correspondence")
            for hidden in ("LABEL", "PRIVATE", "matches", "protocol", "source", "family", "commit"):
                self.assertNotIn(hidden, text)

    def test_protocol_rejects(self):
        suite = pilot()
        _, catalog, sources = run.corpus(suite)
        run.validate(suite, catalog, sources)
        for switch in ("unknown", "outside", "unattributed", "unreviewed", "bad_deps", "duplicate", "reused"):
            spec = copy.deepcopy(suite)
            records = copy.deepcopy(catalog)
            case = spec["cases"][0]
            if switch == "unknown":
                case["id"] = "unknown"
            elif switch == "outside":
                records[case["id"]]["split"] = "train"
            elif switch == "unreviewed":
                case["scope"] = "paper"
            elif switch == "bad_deps":
                case["claims"][0]["deps"] = ["missing"]
            elif switch == "duplicate":
                case["claims"].append(case["claims"][0])
            else:
                source_ids = [] if switch == "unattributed" else ["tina"]
                spec["tracks"]["proof"][0]["artifacts"] = [dict(path="history", sources=source_ids)]
            with self.subTest(switch=switch), self.assertRaises(ValueError):
                run.validate(spec, records, sources)

    def test_placeholder_and_metrics(self):
        for text in ("sorry", "admit", "native_decide", "axiom foo", "rfl\n#eval 1", ""):
            self.assertFalse(safe(text))
        self.assertTrue(safe("apply Nat.mul_pos <;> omega"))
        self.assertTrue(safe("∀ n : Nat, n < 5 → n = 0 ∨ 1 ≤ n"))
        counts = dict(llm_calls=1, model_cost_usd=0, input_tokens=2, output_tokens=3, human_interventions=0)
        for bad in ({}, counts, dict(counts, llm_calls=0), dict(counts, model_cost_usd=float("nan"))):
            with self.assertRaises(ValueError):
                usage(dict(usage=bad))
        self.assertEqual(usage(dict(usage=dict(counts, model="m", pricing_date="d", ledger_sha256="a"*64)))["llm_calls"], 1)

    def test_resume(self):
        suite = pilot()
        suite["tracks"] = {"translation": suite["tracks"]["translation"]}
        for case in suite["cases"]:
            case["family"] = "pilot"
        with tempfile.TemporaryDirectory() as d:
            path, folder = Path(d)/"lock", Path(d)/"out"
            run.store(path, dict(runtime={}, suite=suite, corpus="c"))
            fake = dict(status="timeout", wall_s=3)
            with patch.object(run, "runtime", return_value={}), patch.object(run, "validate"), \
                 patch.object(run, "corpus", return_value=("c", {}, None)), \
                 patch.object(run, "trial", side_effect=[fake, KeyboardInterrupt(), fake]) as trial:
                with self.assertRaises(KeyboardInterrupt):
                    run.execute(path, folder)
                with self.assertRaises(FileNotFoundError):
                    run.report(folder)
                run.execute(path, folder)
                run.execute(path, folder)
                self.assertEqual(trial.call_count, 3)
                self.assertEqual(next(iter(run.report(folder)["tracks"]["translation"]["arms"].values()))["assigned"], 4)
                cell = next(f for f in folder.iterdir() if f.name != "manifest.json")
                cell.write_bytes(cell.read_bytes().replace(b"timeout", b"finished"))
                with self.assertRaises(ValueError):
                    run.execute(path, folder)
                with patch.object(run, "runtime", return_value={"engine": "different"}), self.assertRaises(ValueError):
                    run.execute(path, folder)

    def test_failure_denom(self):
        j = job("correspondence")
        failure = scored(j, dict(status="timeout", wall_s=1))
        self.assertEqual(failure["capped_s"], j["timeout_s"])
        stats = by_arm({("family", "paper", 0): failure})
        self.assertEqual(stats["solved"], 0)
        self.assertEqual(stats["assigned"], 2)
        self.assertEqual(stats["coverage"], 0)
        self.assertIsNone(stats["model_cost_usd"])
        self.assertIsNone(stats["complete_papers"])

    def test_paired_family_bootstrap(self):
        def row(x):
            return dict(fraction=x, all_assigned=x, capped_s=5-x, wall_s=5-x)
        a = {("one", i): row(0) for i in range(20)}
        b = {k: row(1) for k in a}
        self.assertIsNone(paired(a,b)["ci95"])
        for i in range(9):
            a[str(i), "paper"] = b[str(i), "paper"] = row(0)
        report = paired(a,b)
        self.assertEqual(report["macro_success_delta"], 20/29)
        self.assertEqual(report["ci95"]["macro_success_delta"][0], 0)
        self.assertEqual(report["ci95"], paired(a,b)["ci95"])
        with self.assertRaises(ValueError):
            paired(a, {})

    def test_pilot_integrity(self):
        from pilot_report import pilot
        data = pilot()
        self.assertEqual(len(data["protocols"]), 3)
        self.assertEqual(data["tracks"]["paper"]["arms"]["controlled-adaptive"]["status"]["timeout"], 1)
        self.assertEqual(data["tracks"]["proof"]["arms"]["adaptive"]["verified"], 4)
        self.assertIsNone(data["tracks"]["correspondence"]["paired"]["controlled-defeq"]["ci95"])

    def test_shared_audit_boundaries(self):
        import batch
        import sys
        from unittest.mock import Mock
        suite = pilot()
        suite["shared_audit"] = True
        _, catalog, check = run.corpus(suite)
        with self.assertRaises(ValueError):
            run.validate(suite, catalog, check)
        suite["tracks"] = {"proof": suite["tracks"]["proof"]}
        run.validate(suite, catalog, check)
        with tempfile.TemporaryDirectory() as d:
            pkg = Path(d)
            (pkg/"Proofs").mkdir()
            cells = [dict(rows=dict(k=dict(proposal=dict(proof=["rfl"]), lock="lock", expected="spec_p0_k")))
                     for _ in range(2)]
            receipt = dict(expected="spec_p0_k", statement=dict(sha256="lock"), used_local_theorems=[], axioms=[])
            verifier = Mock()
            verifier.audit_batch.return_value = [receipt]*2
            with patch.dict(sys.modules, {"audit_lean": verifier}):
                batch.assemble(pkg, cells)
                self.assertEqual(verifier.audit_batch.call_count, 1)
                for i, cell in enumerate(cells):
                    self.assertTrue(cell["rows"]["k"]["ok"])
                    source = (pkg/f"Proofs/Cell{i}.lean").read_text()
                    self.assertNotIn("import Proofs", source)
                    self.assertIn(f"namespace Cell{i}", source)
                receipt["used_local_theorems"] = ["Cell1.trial_k"]
                with self.assertRaises(ValueError):
                    batch.assemble(pkg, cells)

    @unittest.skipUnless(os.environ.get("STUDY_AUDIT"), "runs both Lean audit gates")
    def test_shared_real(self):
        fixture = pilot()
        fixture.update(shared_audit=True, timeout_s=960, tracks={"proof": fixture["tracks"]["proof"]})
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            spec, lock, out = (directory/n for n in ("suite", "lock", "out"))
            spec.write_bytes(run.encode(fixture))
            run.freeze(spec, lock)
            run.execute(lock, out)
            report = run.report(out)["result"]
            self.assertEqual(report["status"], "finished", report)
            self.assertEqual(len(report["cells"]), 4)
            self.assertEqual(report["arms"]["adaptive"]["verified"], 4)

    def test_prepared_subset_refinement(self):
        from prepare import configuration
        from refinement import generate, introduce
        from unittest.mock import Mock
        import sys

        suite = configuration()
        _, catalog, check = run.corpus(suite)
        run.validate(suite, catalog, check)
        self.assertEqual(sum(len(c["claims"]) for c in suite["cases"]), 29)
        for case in suite["cases"]:
            for claim in case["claims"]:
                self.assertTrue(introduce(claim["reference"]).startswith("intro "))
        j = job()
        rows = public_input(j)
        rows["claims"][0]["statement"] = "∀ (n : Nat), n = n"
        rows["claims"][1]["statement"] = "∀ (f : Nat → Nat) (h : ∀ n, f n = n), f 0 = 0"
        search = Mock()
        search.sweep.return_value = [dict(proof=["rfl"]), dict(proof=None)]
        search.refine.return_value = [dict(proof=["intro f h", "exact h 0"])]
        with patch.dict(sys.modules, {"proof_search": search, "draft_lean": Mock()}), \
             patch("refinement.subprocess.run"), tempfile.TemporaryDirectory() as tmp:
            replies = generate(Path(tmp), rows)
        self.assertEqual(search.refine.call_args.kwargs["starts"], ["intro f h"])
        self.assertEqual(replies["claims"]["weight"]["proof"], ["rfl"])
        self.assertEqual(replies["claims"]["positive"]["proof"][-1], "exact h 0")

    def test_v1_artifact_screen(self):
        suite = pilot()
        suite["corpus"] = "v1"
        freeze, catalog, check = run.corpus(suite)
        train = next(k for k,v in catalog.items() if v["split"] == "train")
        arm = suite["tracks"]["proof"][0]
        payload = b"fixture"
        record = dict(freeze=freeze, kind="index", sha256=run.digest(payload), papers=[train], types=["a"*64])
        arm.update(mode="external", adapter="my_adapter.py",
                   artifacts=[dict(path="index", sources=[train], provenance=record)])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"index").write_bytes(payload)
            run.validate(suite, catalog, check)
            with self.assertRaises(ValueError):
                run.checked_inputs(suite, root)
            for case in suite["cases"]:
                for claim in case["claims"]:
                    claim["type_hashes"] = ["b"*64]
            run.checked_inputs(suite, root)
            claim["type_hashes"].append("a"*64)
            with self.assertRaises(ValueError):
                run.checked_inputs(suite, root)
            claim["type_hashes"].pop()
            (root/"index").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                run.checked_inputs(suite, root)

    def test_blinded_review(self):
        j = job("paper")
        j["case"]["scope"] = "paper"
        rows = [("a", j, j["case"]["claims"][0], {"statement":"True", "proof":["trivial"]}, True)]
        def forms(phase, votes):
            packet = review.packet(None, phase)
            stripped = str(packet)
            self.assertNotIn(j["case"]["id"], stripped)
            self.assertNotIn("reference", stripped)
            self.assertNotIn("label", stripped)
            self.assertNotIn("candidate", stripped)
            self.assertEqual("proof" in stripped, phase == "argument")
            return [dict(reviewer=str(i), packet_sha256=run.digest(run.encode(packet)),
                         decisions=dict(a=dict(verdict=v, evidence="source line 9"))) for i,v in enumerate(votes)]

        with patch.object(review, "items", return_value=rows):
            statement = forms("statement", ["match", "mismatch", "match"])
            argument = forms("argument", ["match", "match"])
            witness = dict(a=dict(confirmed=True, reviewer="reader", receipt_uri="receipt.json"))
            self.assertEqual(review.assess(None, statement[:2], argument, witness)[0]["complete_paper_trials"], 0)
            self.assertEqual(review.assess(None, statement, argument)[0]["complete_paper_trials"], 0)
            self.assertEqual(review.assess(None, statement, argument, witness)[0]["complete_paper_trials"], 1)
            with self.assertRaises(ValueError):
                review.assess(None, [statement[0]]*2)
            with self.assertRaises(ValueError):
                review.assess(None, argument)
            j["case"]["scope"] = "fragment"
            self.assertIsNone(review.assess(None, statement, argument, witness)[0]["complete_paper_trials"])

    @unittest.skipUnless(os.environ.get("STUDY_LEAN"), "requires pinned Lean")
    def test_fresh_defeq(self):
        j = job("translation")
        j["arm"]["commit"] = j["verifier"]
        j["arm"].update(mode="external", code='print(\'{"claims":{"weight":{"statement":"True"},'
                          '"positive":{"statement":"∀ t n : Nat, 0 < n → 0 < (t+1)*n"}},'
                          '"usage":{"llm_calls":0,"input_tokens":0,"output_tokens":0,'
                          '"model_cost_usd":0,"human_interventions":0}}\')')
        result = run.trial(j)
        self.assertEqual(result["status"], "finished", result)
        self.assertFalse(result["rows"]["weight"]["ok"])
        self.assertTrue(result["rows"]["positive"]["ok"])


if __name__ == "__main__":
    unittest.main()
