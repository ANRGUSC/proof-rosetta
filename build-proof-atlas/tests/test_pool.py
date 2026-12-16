"""The pool is advisory. A fresh process must independently check every returned assembly."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from types import SimpleNamespace
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from auto_prove import dispatch, execute, serve
from draft_lean import snapshot
from pool import DraftPool, resources, kill
from proof_search import search


class Scheduler(unittest.TestCase):
    def test_resource_limits(self):
        with patch("pool.capacity", return_value=(12, 8192)):
            waves = [list(range(160))]
            self.assertEqual(resources(8, "shared", 1024, waves)["workers"], 4)
            self.assertEqual(resources(8, "lsp", 1024, waves)["workers"], 1)
            self.assertEqual(resources(0, "auto", None, [[1]], True)["backend"], "lsp")
            self.assertEqual(resources(64, "shared", None, [[1, 2]])["workers"], 2)
            with self.assertRaises(ValueError):
                resources(-1, "shared", None, [[1]])
            with self.assertRaises(ValueError):
                resources(8, "auto", -1, [[1]])

    def test_isolated_closures_and_critical_path(self):
        tasks = {k: dict(deps=[], path=1) for k in "abcd"}
        tasks["a"]["path"] = 2
        tasks["c"]["deps"], tasks["d"]["deps"] = ["a"], ["b"]
        event = threading.Event()
        seen = {}
        def run(slot, chunk, context):
            self.assertEqual(len(chunk), 1)
            key = chunk[0]
            if key == "b":
                self.assertTrue(event.wait(timeout=3), "late sibling blocked ready parent")
            elif key == "c":
                event.set()
            seen[key] = context
            return {key: dict(source=key)}
        solved, _ = dispatch(tasks, list("abcd"), {k: set(v["deps"]) for k,v in tasks.items()},
                             [0,1], run, {})
        self.assertEqual(set(solved), set("abcd"))
        self.assertEqual(seen, dict(a="", b="", c="a", d="b"))

    def test_crash_isolation_and_blocked_descendants(self):
        tasks = {k: dict(deps=[]) for k in "abcd"}
        tasks["c"]["deps"], tasks["d"]["deps"] = ["b"], ["c"]
        def run(slot, ids, ctx):
            if "b" in ids:
                raise TimeoutError()
            return {k: dict(source=k) for k in ids}
        metrics = {}
        solved, results = dispatch(tasks, list("abcd"), {k:set() for k in tasks}, [0], run, metrics)
        self.assertEqual(solved, {"a":"a"})
        self.assertEqual(results["b"]["error"], "TimeoutError")
        self.assertIn("blocked", results["d"])
        self.assertEqual(metrics["retries"], 2)
        with self.assertRaisesRegex(RuntimeError, "Package changed"):
            dispatch(tasks, list("abcd"), {k:set() for k in tasks}, [0],
                     lambda *args: (_ for _ in ()).throw(RuntimeError("Package changed")), {})

    def test_import_product_changes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            olean = root/".lake/build/lib/lean/Test.olean.private"
            olean.parent.mkdir(parents=True)
            old = snapshot(root, None)
            olean.write_text("changed")
            self.assertNotEqual(old, snapshot(root, None))

    def test_server_scope_and_error_recovery(self):
        lines = ['{"claims":["hidden"]}', '{"claims":[]}', '{"claims":"bad"}', 'malformed',
                 '{"reset":true}', '{}', '{"claims":["a"]}']
        out = io.StringIO()
        with patch("auto_prove.request", return_value={"draft":True}) as request:
            serve(SimpleNamespace(claims=["a","b"]), lines, out)
            self.assertEqual([c.args[1] for c in request.call_args_list], [["a","b"],["a"]])
        rows = list(map(json.loads, out.getvalue().splitlines()))
        self.assertTrue(all(r["requires_audit"] and "error" in r for r in rows[:4]))
        self.assertTrue(rows[4]["reset"])

    def test_auto_falls_back(self):
        with TemporaryDirectory() as tmp, DraftPool() as pool:
            with patch("pool.Shared.start", side_effect=RuntimeError("incompatible Lean")):
                cfg = resources(2, "shared", None, [[1,2]])
                pool.prepare(Path(tmp), "import Std", True, cfg, True)
                self.assertEqual(cfg["backend"], "lsp")
                self.assertEqual(len(pool.sessions), 1)

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "Set ELAN_TOOLCHAIN for live worker tests")
    def test_live_concurrent_contexts_warm_restart_and_audit(self):
        with TemporaryDirectory() as tmp, DraftPool(timeout=180) as pool:
            root = Path(tmp)
            (root/"lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
            (root/"lakefile.toml").write_text('name = "Trial"\n[[lean_lib]]\nname = "Targets"\n')
            (root/"Targets.lean").write_text("import Std\ndef A : Prop := ∀ n : Nat, n ≤ n+1\n"
                                             "def B : Prop := 1 = 1\ndef C : Prop := A ∧ B\n")
            subprocess.run(["lake","build","Targets"], cwd=root, check=True)
            tasks = {k: dict(deps=[] if k != "C" else ["A", "B"], name="worker"+k,
                             expected=k, module="Targets", package=str(root), lock=k, hint=h)
                     for k,h in zip("ABC", ("∀ n : Nat, n ≤ n + 1", "1 = 1", "A ∧ B"))}
            plan = dict(tasks=tasks, waves=[["A","B"], ["C"]])
            first = execute(plan, 2, pool=pool, backend="shared")
            second = execute(plan, 2, pool=pool, backend="shared")
            self.assertEqual(first["pool"]["starts"], 1)
            self.assertEqual(second["pool"]["starts"], 0)
            self.assertEqual(first["assembly"], second["assembly"])
            self.assertEqual(set(first["axioms"]), {"worker"+k for k in "ABC"})
            self.assertGreater(second["pool"]["context_hits"], 0)
            lane = pool.sessions[0]
            lane.context = ""
            self.assertTrue(search(lane, "example : True", candidates=["trivial"])["proof"])
            ctx = "theorem hidden : True := by trivial\n"
            def check(i):
                c = ctx if i % 2 else ""
                return pool.server.check(c, "example : True := hidden\n", 0)["diagnostics"]
            with ThreadPoolExecutor(max_workers=2) as p:
                rows = list(p.map(check, range(6)))
            self.assertEqual([any(d["severity"] == 1 for d in row) for row in rows],
                             [True,False]*3)
            with self.assertRaisesRegex(RuntimeError, "Rejected prerequisite"):
                pool.server.check("theorem bad : False := by trivial\n", "", 0)
            self.assertTrue(pool.server.check("", "example : False := bad\n", 0)["diagnostics"])
            kill(pool.server.proc)
            pool.server.proc.wait(timeout=10)
            third = execute(plan, 2, pool=pool, backend="shared")
            self.assertGreaterEqual(third["pool"]["retries"], 1)
            self.assertEqual(third["assembly"], first["assembly"])


if __name__ == "__main__":
    unittest.main()
