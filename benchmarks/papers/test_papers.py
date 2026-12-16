"""Offline tests. No final IDs, source papers or screening artifacts required."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import (load, load_pair, _snapshot, validate_sources, ROOT, FREEZE_SHA256,
               checked_artifact)
from .build import families, partition, h
from .final_release import resolve
from .inventory import inventory, sample
from .screen import build_index, clean_rows, type_digest


def mock_row(k, **kwargs):
    row = dict(authors=[k], title=k, edition=k+"v1", abstract="", repos=[], group="early")
    return dict(row, **kwargs)


class Papers(unittest.TestCase):
    def test_frozen_counts_and_families(self):
        info, _ = _snapshot()
        rows = load()
        self.assertEqual(info["counts"], dict(train=905, dev=293, held_out=195))
        self.assertEqual(Counter(r["split"] for r in rows.values()), dict(train=905, dev=293))
        train = {r["family"] for r in rows.values() if r["split"] == "train"}
        dev = {r["family"] for r in rows.values() if r["split"] == "dev"}
        self.assertFalse(train & dev)
        self.assertEqual(len(train), 777)
        self.assertEqual(len(dev), 259)
        self.assertEqual(load_pair(), {k: rows[k] for k in ("tina", "markov")})
        self.assertTrue(all(r["split"] == "dev" for r in load_pair().values()))
        self.assertTrue(all(r["split"] == "dev" for r in rows.values()
                            if r.get("evidence") == "reported_lean"))

    def test_tamper(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp)
            manifest = (ROOT / "freeze.json").read_bytes()
            (target / "freeze.json").write_bytes(manifest)
            for name in json.loads(manifest)["sha256"]:
                (target / name).write_bytes((ROOT / name).read_bytes())
            path = target / "papers.csv"
            path.write_bytes(path.read_bytes().replace(b",dev,", b",train,", 1))
            with self.assertRaisesRegex(ValueError, "papers.csv"):
                _snapshot(target)
            (target / "freeze.json").write_bytes(manifest + b" ")
            with self.assertRaisesRegex(ValueError, "freeze.json"):
                _snapshot(target)

    def test_transitive_families(self):
        text = " ".join("word" + str(n) for n in range(50))
        rows = dict(a=mock_row("a", title="My paper!", authors=["Á. Smith"]),
                    b=mock_row("b", authors=["A Smith"], repos=["Owner/Proof.git"]),
                    c=mock_row("c", repos=["owner/proof"]), d=mock_row("d", edition="cv2"),
                    e=mock_row("e", title="my paper", abstract=text),
                    f=mock_row("f", abstract=text + "  extra text"),
                    g=mock_row("g", title="A theorem about stochastic time delays"),
                    i=mock_row("i", title="A theorem about deterministic time delays"))
        roots = families(rows)
        self.assertEqual(len({roots[k] for k in "abcdef"}), 1)
        self.assertEqual(roots["g"], roots["i"])
        self.assertNotEqual(roots["g"], roots["a"])

    def test_reserve_collision_and_synthetic_release(self):
        rows = dict(tina=mock_row("ta", group="exposed"), markov=mock_row("ma", group="exposed"),
                    later=mock_row("lt", authors=["ta"], group="reserve"),
                    isolated=mock_row("it", group="reserve"))
        public, commits, excluded = partition(rows)
        self.assertEqual(excluded, 1)
        self.assertEqual(set(public), {"tina", "markov"})
        self.assertEqual(set(commits), {h("itv1")})
        test = dict(sampled_records=[dict(arxiv_id="lt"), dict(arxiv_id="it")])
        self.assertEqual(resolve(test, commits)[0]["edition"], "itv1")
        with self.assertRaises(ValueError):
            resolve(dict(sampled_records=[]), commits)

    def test_date_quarantine_preserves_denominator(self):
        rows = load()
        ambiguous = [k for k, r in rows.items() if r.get("date_mismatch")]
        self.assertEqual(Counter(rows[k]["split"] for k in ambiguous), dict(train=12, dev=4))
        for k in ambiguous:
            with self.assertRaises(ValueError):
                validate_sources("markov", [k])

    def test_provenance(self):
        rows = load()
        train = next(k for k, v in rows.items() if v["split"] == "train")
        validate_sources("tina", [train])
        for key, origins in (("unknown", []), ("tina", ["markov"]), (train, [train]),
                             ("markov", [train, "unknown"]), ("tina", "x")):
            with self.assertRaises(ValueError):
                validate_sources(key, origins)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "index"
            path.write_bytes(b"draft")
            record = dict(freeze=FREEZE_SHA256, kind="index", papers=[train],
                          sha256=sha256(b"draft").hexdigest(), types=[h("x")])
            self.assertEqual(checked_artifact("tina", [h("y")], path, record), b"draft")
            with self.assertRaises(ValueError):
                checked_artifact("tina", [h("x")], path, record)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                checked_artifact("tina", [h("y")], path, record)

    def test_semantic_exclusion_before_indexing(self):
        train = next(k for k, v in load().items() if v["split"] == "train")

        def decl(name, module="A", typ=":Nat", deps=()):
            return [name, module, "thm", "", [typ], [], deps, []]

        rows = [decl("ok"), decl("duplicate", typ=":Bool"), decl("caller", deps=["duplicate"]),
                decl("alias", typ=":caller"), decl("missing", deps=["Other.hidden"]),
                decl("dev", module="B"), decl("forbidden")]
        clean, bad = clean_rows(rows, "markov", {"A": [train]}, [[":Bool"]],
                                trusted_names=["Bool", "Nat"], blocked_names=["forbidden"])
        self.assertEqual(clean, [rows[0]])
        self.assertEqual(len(bad), 6)
        self.assertNotEqual(type_digest(["$0"]), type_digest(["$1"]))
        with self.assertRaises(ValueError):
            clean_rows(rows, "markov", {"A": ["tina"]}, [[":Bool"]])

    def test_screened_sqlite_and_descriptor(self):
        import sqlite3
        train = next(k for k, v in load().items() if v["split"] == "train")
        rows = [
            ["keep", "Pilot", "thm", "True", [":True"], [], [], []],
            ["omit", "Pilot", "thm", "False", [":False"], [], [], []],
            ["alsoOmit", "Pilot", "thm", "True", [":True"], ["omit"], ["omit"], []],
        ]
        policy = dict(targets=["tina", "markov"], origins={"Pilot": [train]},
                      blocked_types=[[":False"]], trusted_names=["True", "False"])
        with TemporaryDirectory() as tmp:
            export = Path(tmp) / "rows"
            export.write_text("".join("ROSETTA_DECL " + json.dumps(r) + "\n" for r in rows)
                              + "ROSETTA_END 3 0\n")
            db_path = Path(tmp) / "index.db"
            descriptor = build_index(export, db_path, policy)
            self.assertEqual(descriptor["sources"], [train])
            self.assertEqual(descriptor["provenance"]["types"], [type_digest([":True"])])
            db = sqlite3.connect(db_path)
            try:
                self.assertEqual(db.execute("SELECT name,uses FROM semantic_decls").fetchall(),
                                 [("keep", 0)])
            finally:
                db.close()
            with self.assertRaises(ValueError):
                checked_artifact("tina", [type_digest([":True"])], db_path, descriptor["provenance"])

    def test_inventory_does_not_copy_text(self):
        tex = rb"""\documentclass{article}
\newtheorem{thm}{Theorem}
\begin{thm}\label{a} First text\end{thm}
\begin{thm} Second text\end{thm}
\begin{proof}Hidden details, by \ref{a}.\end{proof}
"""
        report = inventory(tex)
        self.assertNotIn("Hidden details", json.dumps(report))
        self.assertNotIn("First text", json.dumps(report))
        self.assertEqual(len(report["candidate_dependencies"]), 1)
        self.assertEqual(len(report["source_mappings"]), 1)

    def test_cutoff_is_not_cleanliness(self):
        from datetime import date
        from .temporal import sensitivity, classify

        self.assertEqual(sensitivity(date(2026, 10, 31))["reserved_after_min"], 195)
        mid = sensitivity(date(2026, 11, 5))
        self.assertEqual((mid["reserved_after_min"], mid["reserved_after_max"]), (0, 195))
        self.assertEqual(sensitivity(date(2026, 11, 30))["reserved_after_max"], 0)
        row = dict(known_overlap=False, independent_review="review", cutoff="2026-09-01",
                   earliest_circulation="2026-09-01", circulation_evidence="source", model_id="vendor-pin")
        self.assertEqual(classify(row), "uncertain")
        row.update(cutoff_evidence="provider-doc")
        self.assertEqual(classify(row), "possibly_seen")
        row.update(earliest_circulation="2026-09-02")
        self.assertEqual(classify(row), "post_cutoff_candidate")
        self.assertEqual(classify(dict(row, known_overlap=True)), "exclude")
        self.assertEqual(classify(dict(row, private=True)), "uncertain")

    def test_expanded_selection_and_statement_collision(self):
        from .scan import cohort, Evidence
        rows = load()
        ids = cohort(rows)
        self.assertEqual(len(ids), 117)
        self.assertEqual(len({rows[k]["family"] for k in ids}), 117)
        self.assertEqual(Counter(rows[k]["split"] for k in ids), {"train": 90, "dev": 27})
        evidence = Evidence()
        tex = rb"""\documentclass{article}
\begin{theorem}\label{a}By induction, $x \leq 5$.\end{theorem}
\begin{proof}See \cite{source}.\end{proof}
"""
        inventory(tex, observe=lambda t, c: evidence.observe("a", t, c))
        inventory(tex.replace(b"{a}", b"{b}"), observe=lambda t, c: evidence.observe("b", t, c))
        overlap = evidence.overlaps({"a": {"split": "train"}, "b": {"split": "dev"}})
        self.assertEqual(list(overlap["statement"].values()), [["a", "b"]])
        self.assertEqual(evidence.features["a"]["signals"], ["induction", "inequality"])
        self.assertEqual(evidence.features["a"]["cited"], 0)

    def test_incomplete_sources_stay_in_denominator(self):
        from .scan import Evidence, summarize
        from .inventory import process
        rows = {"dup": dict(edition="2609.00001v1", split="train", category="math.PR"),
                "missing": dict(edition="2609.00002v1", split="dev", category="math.PR")}
        tex = rb"""\documentclass{article}
\begin{lemma}\label{a}A\end{lemma}
\begin{lemma}\label{a}B\end{lemma}
"""
        with TemporaryDirectory() as d:
            cache = Path(d)
            (cache / rows["dup"]["edition"]).write_bytes(tex)
            obs = Evidence()
            result = process(cache, rows, list(rows), False, observe=obs.observe)
            report = summarize(result, rows, obs)
            self.assertEqual(report["totals"]["fetched"], 1)
            self.assertEqual(report["totals"]["papers"], 2)
            self.assertEqual(report["totals"]["anchors"], 0)
            self.assertEqual(report["records"][0]["discarded"], 2)
            self.assertEqual(report["records"][1]["error"], "Missing source archive")

    def test_preamble_is_not_always_root(self):
        from .inventory import inspect_source
        from unittest.mock import patch
        files = {"preamble.tex": rb"\documentclass{article}",
                 "main.tex": rb"\input{preamble}\begin{document}\begin{lemma}A\end{lemma}"}
        with patch(__package__ + ".inventory.arxiv.source_files", return_value=files):
            report = inspect_source(b"")
            self.assertEqual(report["recovery"]["main"], "main.tex")
            self.assertEqual(len(report["claims"]), 1)
            files["main.tex"] += rb"\input{missing}"
            report = inspect_source(b"")
            self.assertIn("error", report)
            self.assertEqual(report["raw_openings"], 1)
            self.assertNotIn("claims", report)

    def test_heading_diagnostics_never_count_as_anchors(self):
        from .inventory import inspect_source
        report = inspect_source(rb"\documentclass{article}{\bf Lemma 3.1.}A\textbf{Theorem 4}B")
        self.assertEqual(report["bold_headings"], 2)
        self.assertNotIn("claims", report)
        self.assertEqual(inspect_source(b"%PDF-1.4")["error"], "PDF-only submission")

    def test_aggregate_source_receipts(self):
        from .scan import cohort
        rows = load()
        data = json.loads((ROOT / "source-scan.json").read_bytes())
        self.assertEqual(data["freeze"], FREEZE_SHA256)
        self.assertEqual([x["id"] for x in data["records"]], cohort(rows))
        totals = data["totals"]
        self.assertEqual(totals["fetched"], 116)
        self.assertEqual(totals["with_anchors"], 100)
        self.assertEqual(sum(1 for x in rows.values() if x["split"] == "train"
                             and not x["date_mismatch"] and not x.get("exposed_solution")), 891)
        flags = {x["id"] for x in data["records"] if x.get("mentions_formal")}
        self.assertEqual(flags, {"2609.04654", "2609.05847"})
        for k in flags:
            with self.assertRaises(ValueError):
                validate_sources("tina", [k])
        for k in ("anchors", "edges", "provisional", "adjacent"):
            self.assertEqual(totals[k], sum(x[k] for x in data["records"]))
        for x in data["records"]:
            row = rows[x["id"]]
            self.assertEqual(x["split"], row["split"])
            self.assertEqual(x["edition"], row["edition"])
            self.assertEqual(sum(x["kinds"].values()), x["anchors"])
            self.assertRegex(x["inventory_sha256"], "^[a-f0-9]{64}$")
            if x["archive_sha256"] is None:
                self.assertIn("error", x)
            else:
                self.assertRegex(x["archive_sha256"], "^[a-f0-9]{64}$")

    def test_dev_sample_only(self):
        rows = load()
        records = json.loads((ROOT / "development-inventory.json").read_bytes())["records"]
        self.assertEqual([r["paper"] for r in records], sample(rows))
        self.assertEqual(len(records), 11)
        self.assertEqual(sum(len(r.get("claims", [])) for r in records), 217)
        self.assertEqual(sum("error" in r for r in records), 1)
        for row in records:
            self.assertEqual(rows[row["paper"]]["split"], "dev")
            self.assertEqual(rows[row["paper"]]["edition"], row["edition"])


if __name__ == "__main__":
    unittest.main()
