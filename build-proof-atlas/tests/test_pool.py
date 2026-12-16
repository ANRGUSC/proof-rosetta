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
from pool import DraftPool, Shared, resources, kill
from proof_search import search


class Scheduler(unittest.TestCase):
    def test_resource_limits(self):
        with patch("pool.capacity", return_value=(12, 8192)):
            waves = [list(range(160))]
            self.assertEqual(resources(8, "shared", 1024, waves)["workers"], 4)
            self.assertEqual(resources(8, "lsp", 1024, waves)["workers"], 1)
            self.assertEqual(resources(0, "auto", None, [[1]], True)["backend"], "lsp")
            self.assertEqual(resources(0, "auto", None, [[1]], False)["backend"], "lsp")
            self.assertEqual(resources(8, "auto", 1024, waves)["backend"], "lsp")
            self.assertEqual(resources(8, "auto", 1024, waves)["workers"], 1)
            self.assertEqual(resources(64, "shared", None, [[1, 2]])["workers"], 2)
            self.assertEqual(resources(1, "shared", None, waves, threads=4)["threads"], 4)
            with self.assertRaises(ValueError):
                resources(2, "lsp", None, waves, threads=4)
            with self.assertRaises(ValueError):
                resources(-1, "shared", None, [[1]])
            with self.assertRaises(ValueError):
                resources(8, "auto", -1, [[1]])

    @patch("auto_prove.capacity", return_value=(8, 4096))
    def test_isolated_closures_and_critical_path(self, _capacity):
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

    def test_resize_reuses_base_until_lock_changes(self):
        with TemporaryDirectory() as tmp, DraftPool() as pool:
            with patch("pool.Shared.start") as start, patch("pool.capacity", return_value=(8, 8192)):
                for n, lock in [(1, "old"), (4, "old"), (2, "new")]:
                    cfg = resources(n, "shared", None, [[1,2,3,4]], threads=4)
                    pool.prepare(Path(tmp), "import Std", True, cfg, False, {"a":lock})
                    self.assertEqual(len(pool.sessions), n)
                self.assertEqual(start.call_count, 2)

    def test_transport_timeout_and_bad_frame_restart(self):
        # Exercise actual pipe/process recovery without requiring Lean or accepting any proof.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"lean-toolchain").write_text("test")
            child = root/"probe.py"
            child.write_text("""
import json, sys, time
input()
print('ROSETTA {"id":0,"result":{"import_ns":1000}}', flush=True)
for line in sys.stdin:
    req = json.loads(line)
    if req["body"] == "hang":
        time.sleep(60)
    reply = {"reused":0, "body_ns":10, "context_ns":0, "diagnostics":[]}
    if req["body"] == "bad":
        reply = None
    print("ROSETTA " + json.dumps(dict(id=req["id"],result=reply)), flush=True)
""")
            with patch("pool.select_lake", return_value=[sys.executable, "-u", str(child)]):
                service = Shared(root, "import Std", 1, 10)
                try:
                    service.start()
                    service.timeout = .1
                    with self.assertRaises(TimeoutError):
                        service.check("", "hang", 0)
                    service.timeout = 10
                    with self.assertRaisesRegex(RuntimeError, "Invalid Lean worker response"):
                        service.check("", "bad", 0)
                    self.assertEqual(service.check("", "fresh", 0)["diagnostics"], [])
                    self.assertEqual(service.stats["starts"], 3)
                    self.assertGreater(service.stats["rpc_s"], 0)
                finally:
                    service.close()

    def test_low_memory_releases_resident_service_before_fresh_check(self):
        with TemporaryDirectory() as tmp, DraftPool() as pool:
            single = dict(tasks={"a": dict(package=tmp, deps=[], module="Target", name="proof",
                                          expected="A", hint="True", lock="lock")},
                          waves=[["a"]])
            def independent(*args):
                self.assertFalse(pool.sessions)
                return {"proof":[]}
            with patch("auto_prove.capacity", return_value=(8, 700)), patch(
                    "auto_prove.sweep", return_value=[dict(proof=["trivial"]), dict(proof=None)]), patch(
                    "auto_prove.independent", side_effect=independent) as check:
                output = execute(single, pool=pool)
                self.assertTrue(output["pool"]["released_before_check"])
                check.assert_called_once()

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
            first = execute(plan, 2, pool=pool, backend="shared", quick=True)
            second = execute(plan, 2, pool=pool, backend="shared", quick=True)
            self.assertEqual(first["pool"]["starts"], 1)
            self.assertEqual(second["pool"]["starts"], 0)
            self.assertEqual(first["assembly"], second["assembly"])
            limited = execute(plan, 2, pool=pool, backend="shared", quick=True, draft_heartbeats=10000)
            self.assertEqual(limited["pool"]["draft_heartbeats"], 10000)
            self.assertNotIn("maxHeartbeats", limited["assembly"])
            self.assertEqual(limited["assembly"], first["assembly"])
            self.assertEqual(set(first["axioms"]), {"worker"+k for k in "ABC"})
            self.assertGreater(second["pool"]["context_hits"], 0)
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
            third = execute(plan, 2, pool=pool, backend="shared", quick=True)
            self.assertGreaterEqual(third["pool"]["retries"], 1)
            self.assertEqual(third["assembly"], first["assembly"])

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "Set ELAN_TOOLCHAIN for full tactic imports")
    def test_live_portfolio_in_shared_context(self):
        # Exercise full-mode helpers separately from forced restart tests on the small Std DAG.
        with TemporaryDirectory() as tmp, DraftPool() as pool:
            root = Path(tmp)
            (root/"lean-toolchain").write_text(os.environ["ELAN_TOOLCHAIN"])
            (root/"lakefile.toml").write_text('name = "Trial"\n')
            subprocess.run(["lake", "update"], cwd=root, check=True)
            cfg = resources(1, "shared", None, [[1]])
            pool.prepare(root, "import Std", False, cfg, False)
            for _ in range(2):
                self.assertTrue(search(pool.sessions[0], "example : True", candidates=["trivial"])["proof"])
            self.assertEqual(pool.server.stats["starts"], 1)
            self.assertGreater(pool.server.stats["context_hits"], 0)
            self.assertGreater(pool.server.stats["rpc_s"], 0)


if __name__ == "__main__":
    unittest.main()
