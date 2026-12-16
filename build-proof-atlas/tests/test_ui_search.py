"""Dashboard regression tests. Fixtures exercise rendering only. No Lean receipt is issued."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import atlas
import search_view


def fixture(root):
    """Draft, blocked parent, negative lead and an unrelated conjecture."""
    def put(name, text):
        dest = root/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(text.encode())
        return dict(path=name, sha256=hashlib.sha256(dest.read_bytes()).hexdigest())

    tex = put("paper.tex", (
        r"\begin{lemma}[Capacity bound]\label{lem:a}A quorum fits.\end{lemma}" "\n"
        r"\begin{theorem}[Joint bounds]\label{thm:b}Both bounds hold.\end{theorem}" "\n"
        r"\begin{lemma}[Boolean example]\label{lem:c}All Booleans are true.\end{lemma}" "\n"
        r"\begin{conjecture}[Tightness]\label{q}The bound is tight.\end{conjecture}"
    ))
    source = put("lean/Statements.lean", "def A : Prop := True\ndef B : Prop := A\ndef C : Prop := False\n")
    pdf = put("paper.pdf", "test")
    reader = dict(claims={"q": dict(draft_search=dict(outcome="spoof"), audit_bindings=dict(statement="spoof")),
                          "lem:a": dict(reference="Lemma 1"), "thm:b": dict(reference="Theorem 1")},
                  dependencies=[dict(claim="thm:b", prerequisite="lem:a", reason="Uses the capacity bound")])
    put("reader.json", json.dumps(reader))
    work, locks = {}, {}
    for line, (cid, expected) in enumerate((("lem:a","A"),("thm:b","B"),("lem:c","C")), 1):
        locks[cid] = hashlib.sha256(expected.encode()).hexdigest()
        constant = dict(name=expected, file="Statements.lean", lines=[line, line], sha256=locks[cid],
                        pp_no_notation=f"def {expected} : Prop := " + ("True", "A", "False")[line-1])
        receipt = dict(statement_only=True, statements=["Statements"], expected=expected, axioms=[],
                       toolchain="test-pin", checked_inputs={"Statements.lean": source["sha256"]},
                       statement=dict(sha256=locks[cid], expected=expected, constants=[constant]))
        put(expected+".json", json.dumps(receipt))
        work[cid] = dict(status="drafted", statement_check=dict(
            package="lean", expected=expected, audit=expected+".json"))
    put("project.json", json.dumps(dict(schema_version=1, title="Quorum inequalities", edition="Test",
        tex=[tex], pdf=pdf, reader="reader.json", environments=["theorem","lemma","conjecture"],
        proof_work={"mode":"paper"}, work=work, hosting={"decision":"local"})))
    return dict(draft=True, requires_audit=True, locks=locks, assembly="UNPUBLISHED_DRAFT_8c50c6",
                pool=dict(workers=2, workers_requested=0, backend="shared", search_s=1.2, startup_s=0.45, independent_s=0.321,
                          retries=0, starts=1, context_hits=2, sent_bytes=1373, received_bytes=342),
                results={"lem:a":dict(draft=True, proof=["UNPUBLISHED_DRAFT_8c50c6"], retrieval="semantic", premise_count=4,
                                      strategy="beam", attempts=5, elapsed_ms=7.2, trace=["UNPUBLISHED_DRAFT_8c50c6"]),
                         "thm:b":dict(draft=True, proof=None, blocked="UNPUBLISHED_DRAFT_8c50c6"),
                         "lem:c":dict(draft=True, proof=None, negation=["UNPUBLISHED_DRAFT_8c50c6"], error="UNPUBLISHED_DRAFT_8c50c6")})


class SearchUI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = fixture(self.root)
        self.report = self.root/"private.json"
        self.dist = self.root/"dist"

    def build(self, annotate=True):
        self.report.write_text(json.dumps(self.data))
        with redirect_stdout(io.StringIO()):
            atlas.build(self.root, search_report=self.report if annotate else None)
        page = (self.dist/"progress.html").read_text(encoding="utf8")
        reader = (self.dist/"proofs/index.html").read_text(encoding="utf8")
        data = json.loads(reader.split('id="atlas-data" type="application/json">')[1].split("</script>")[0])
        return page, {c["id"]: c for c in data["claims"]}

    def test_opt_in_annotations_and_no_badges(self):
        page0, before = self.build(False)
        self.assertNotIn('id="draft-search"', page0)
        manifest = (self.dist/"VERIFICATION.md").read_bytes()
        page, claims = self.build()
        self.assertIn("0 of 3 stated results closed", page)
        self.assertIn("Unresolved prerequisites · 1", page)
        self.assertIn("1 downstream result, 1 headline", page)
        self.assertIn("2 workers (adaptive)", page)
        self.assertIn("Independent check 0.321 s", page)
        self.assertIn("Remaining search 0.750 s", page)
        self.assertIn("Semantic retrieval on 1 claim", page)
        self.assertIn("Draft search · Negation candidate", page)
        self.assertIn(hashlib.sha256(self.report.read_bytes()).hexdigest(), page)
        self.assertEqual(claims["lem:a"]["draft_search"]["premise_count"], 4)
        self.assertEqual(claims["lem:a"]["draft_search"]["strategy"], "beam")
        self.assertEqual(claims["lem:c"]["resolution"], "open")
        self.assertEqual(claims["lem:a"]["audit_scope"], "Statement only")
        self.assertEqual(claims["thm:b"]["audit_bindings"]["statement"], self.data["locks"]["thm:b"])
        self.assertNotIn("draft_search", claims["q"])
        self.assertNotIn("audit_bindings", claims["q"])
        for cid, row in claims.items():
            self.assertEqual(before[cid]["verification"], row["verification"])
        for path in self.dist.rglob("*.html"):
            self.assertNotIn(b"UNPUBLISHED_DRAFT_8c50c6", path.read_bytes())
        self.assertEqual(manifest, (self.dist/"VERIFICATION.md").read_bytes())
        self.assertEqual((page0, before), self.build(False))

    def test_shared_paths_count_once_and_cycles_terminate(self):
        reader_path = self.root/"reader.json"
        reader = json.loads(reader_path.read_bytes())
        # A -> B, A -> C -> B, C -> conjecture, B -> A. Only B and C count downstream of A.
        reader["dependencies"].extend([
            dict(claim="lem:c", prerequisite="lem:a"),
            dict(claim="thm:b", prerequisite="lem:c"),
            dict(claim="q", prerequisite="lem:c"),
            dict(claim="lem:a", prerequisite="thm:b"),
        ])
        reader_path.write_text(json.dumps(reader))
        page, _ = self.build(False)
        self.assertIn("Unresolved prerequisites · 3", page)
        self.assertIn("2 downstream results, 1 headline", page)
        self.assertNotIn("3 downstream results", page)

    def test_reject_mixed_or_stale_locks(self):
        self.data["locks"]["lem:c"] = "0"*64
        with self.assertRaisesRegex(ValueError, "outdated"):
            self.build()
        self.data = fixture(self.root)
        (self.root/"lean/Statements.lean").write_text("changed")
        with self.assertRaisesRegex(ValueError, "outdated"):
            self.build()
        _, claims = self.build(False)
        self.assertNotIn("audit_bindings", claims["lem:a"])

    def test_reject_missing_or_forged_fields(self):
        for key, value in (("draft", 1), ("requires_audit", False), ("results", {}),
                           ("pool", {"workers": True}), ("pool", {"independent_s": float("nan")}),
                           ("pool", {"starts": -1}), ("pool", {"workers": "<b>"})):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.report.write_text(json.dumps({**self.data, key:value}))
                search_view.project_report(self.report, self.data["locks"])
        self.data["results"]["lem:a"]["negation"] = ["unexpected"]
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.build()

    def test_no_assembly_no_check_or_overlapping_timing(self):
        self.data["pool"]["startup_s"] = 1.5
        self.data["results"]["lem:a"]["proof"] = None
        page, _ = self.build()
        self.assertNotIn("Independent check", page)
        self.assertNotIn("Remaining search", page)
        self.assertIn("Search including any startup 1.200 s", page)

    def test_previous_report_and_unknown_strategy(self):
        del self.data["pool"]
        self.data["results"]["lem:a"].update(strategy="UNPUBLISHED_DRAFT_8c50c6", retrieval="UNPUBLISHED_DRAFT_8c50c6")
        page, claims = self.build()
        self.assertNotIn("search-pool", page)
        self.assertNotIn("UNPUBLISHED_DRAFT_8c50c6", json.dumps(claims))
        self.assertNotIn("retrieval", claims["lem:a"]["draft_search"])


    @unittest.skipUnless(os.environ.get("ROSETTA_TEST_CHROMIUM"), "Optional Playwright browser checks")
    def test_reader_filters_and_activity(self):
        from playwright.sync_api import sync_playwright

        self.build()
        now = int(time.time())
        feed = dict(runs=[dict(claim="lem:a", task="Checking the bound", phase="checking",
                               updated=now, expires=now+300)])
        def serve(route):
            parsed = urlparse(route.request.url)
            if parsed.hostname != "atlas.test":
                return route.abort()
            if parsed.path == "/paper/activity.json":
                return route.fulfill(json=feed)
            target = self.dist / parsed.path.removeprefix("/paper/")
            if not target.is_file() or not target.resolve().is_relative_to(self.dist):
                return route.abort()
            route.fulfill(path=target)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ["ROSETTA_TEST_CHROMIUM"],
                                                args=["--disable-gpu", "--disable-dev-shm-usage"])
            page = browser.new_page()
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", serve)
            for width in (1350, 375, 320):
                with self.subTest(width=width):
                    page.set_viewport_size({"width": width, "height": 840})
                    page.goto("https://atlas.test/paper/progress.html")
                    page.locator("#inventory-filter").select_option("active")
                    page.locator(".working:visible").wait_for()
                    self.assertEqual(page.locator("li[data-claim]:visible").count(), 1)
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                    page.locator("#inventory-filter").select_option("stalled")
                    self.assertEqual(page.locator("li[data-claim]:visible").count(), 1)
                    page.locator("#inventory-query").fill("other")
                    self.assertEqual(page.locator("#inventory-count").inner_text(), "0 of 4 shown")
                    page.locator("#inventory-reset").click()
                    page.locator("#inventory-query").fill("lem:a")
                    page.locator(".draft-link:visible").click()
                    page.locator(".reader-activity.working").wait_for()
                    page.locator(".audit-binding summary").click()
                    self.assertIn(self.data["locks"]["lem:a"], page.locator("#content").inner_text())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                    page.locator("#search").fill("semantic")
                    self.assertEqual(page.locator(".claim-choice").count(), 1)
                    page.locator("#graph-nav").click()
                    self.assertIn("Paper dependency", page.locator(".graph-inspector").inner_text())
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            browser.close()
            self.assertFalse(errors)


if __name__ == "__main__":
    unittest.main()
