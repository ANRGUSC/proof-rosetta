"""Default tests are dependency-free. Set ELAN_TOOLCHAIN for actual Lean replays."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import atlas
from correspondence import workflow, kernel, readers, project
from correspondence.language import parse, from_english, from_tex
from correspondence.compare import compare, evaluate
from correspondence.repair import converge


class Language(unittest.TestCase):
    def test_english(self):
        for expr in ["∀ n f : Nat, n = 3*f+1 → n+f < 2*(2*f+1)",
                     "∀ x : Int, ∃ y : Int, y = x + -1 ∧ y < x",
                     "∀ x y : Nat, ¬ (x = y ∨ x > y) → (x < y ↔ y ≥ x+1)",
                     "True → False", "∀ n : Int, n^2 ≥ 0", "∀ a b : Nat, a / b = a % b"]:
            c = parse(expr)
            self.assertEqual(from_english(c.english()), c)
            self.assertEqual(parse(c.lean()).lean(), c.lean())

    def test_full_consumption_and_types(self):
        for expr in ["by sorry", "x = x", "∀ x : Nat, ∀ x : Nat, x=x",
                     "∀ n : Nat, n = 1 = 2", "False /- hi -/", "True\n#eval 2",
                     "∀ a : Int, ∀ b : Nat, a=b", "False + True", "¬ 5",
                     "3 = 3 trailing", "∀ n : Nat, n ^ n = n", "∀ _ : Nat, True",
                     "∀ a : Nat, a : Int", "∀ a : Nat, (1 : Int) < a"]:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                parse(expr)
        for text in ["Then True. Except at zero.", "Occasionally. Then True.",
                     "Assume True. For every integer x. Then x equals x.",
                     "Define k as k plus 1. Then k equals 2."]:
            with self.assertRaises(ValueError):
                from_english(text)

    def test_two_source_routes(self):
        one = from_english("For every natural number n. Define q as n plus 1. "
                           "Assume q is at most 4. Then n is less than 4.")
        two = from_tex(r"\[\forall n \in \mathbb{N}, n+1\leq 4 \implies n < 4\]")
        self.assertEqual(one, two)
        with self.assertRaises(ValueError):
            from_tex(r"$\forall n \in \mathbb{N}, n/2<3$")

    def test_arithmetic(self):
        for expr, expected in [("2 - 5", 0), ("5 / 0", 0), ("5 % 0", 5)]:
            self.assertEqual(evaluate(parse(expr+" = 1").output[1], (), "Nat"), expected)
        for a, b, q, r in [(-7,-2,4,1), (-7,2,-4,1), (7,-2,-3,1)]:
            for op, result in [("/", q), ("%", r)]:
                self.assertEqual(evaluate((op, ("var",0), ("var",1)), (a,b), "Int"), result)


class Search(unittest.TestCase):
    def test_true_drift(self):
        x = parse("∀ n : Nat, n < 4 → n ≤ 4")
        y = parse("∀ n : Nat, n < 3 → n ≤ 4")
        report = compare(x, y)
        self.assertEqual(report["status"], "different")
        self.assertEqual(report["counterexamples"][0]["assignment"], [3])
        self.assertFalse(compare(y, x)["counterexamples"][0]["paper"])

    def test_quantifiers_and_output(self):
        x = parse("∀ n : Nat, ∃ k : Nat, n < k")
        y = parse("∃ k : Nat, ∀ n : Nat, n < k")
        self.assertEqual(compare(x, y)["status"], "different")
        a = parse("∀ n : Nat, n = 0 → n ≤ 1")
        b = parse("∀ n : Nat, n = 0 → n ≤ 2")
        self.assertEqual(compare(a, b)["counterexamples"][0]["role"], "output")
        self.assertEqual(compare(a, parse("∀ k : Nat, 0=k → 1≥k"))["status"], "normalized")
        self.assertEqual(compare(a, b, budget=0)["status"], "unresolved")

    def test_warn_vacuity(self):
        x = parse("∀ n : Nat, n < 0 → n < 0")
        self.assertIn("no joint witness found", compare(x,x)["concerns"]["paper"])
        self.assertIn("conclusion assumed directly", compare(x,x)["concerns"]["paper"])
        x = parse("∀ n : Nat, n / n = 1")
        self.assertIn("zero divisor", compare(x,x)["concerns"]["lean"][0])

    def test_no_truth_collapse(self):
        x = parse("∀ n : Nat, n=n")
        y = parse("∀ n : Nat, 1=1")
        self.assertEqual(compare(x,y)["status"], "unresolved")
        self.assertIsNone(converge(x,y)[0])

    def test_root_probe(self):
        x = parse("∀ a b : Nat, a = b^2 → a > 0")
        y = parse("∀ a b : Nat, a = b^2 → a ≠ 9998200081 → a > 0")
        self.assertEqual(compare(x, y)["counterexamples"][0]["assignment"], [9998200081,99991])

    @unittest.skipUnless(importlib.util.find_spec("z3"), "optional z3-solver")
    def test_smt(self):
        x = parse("∀ n : Nat, n%7=4 → n ≤ 3")
        y = parse("∀ n : Nat, n%7=4 → n ≤ 4")
        self.assertEqual(compare(x,y,budget=0,smt=True)["counterexamples"][0]["assignment"], [4])
        x = parse("∀ n : Nat, n<0 → n=1")
        self.assertEqual(compare(x,x,smt=True)["smt"]["paper-feasible"]["status"],"unsat")

    def test_repair_and_cycle(self):
        x = parse("∀ n : Nat, n < 4 → n ≤ 5")
        y = parse("∀ n : Nat, n < 2 → n ≤ 3")
        fixed, history = converge(x, y)
        self.assertEqual(fixed, x)
        self.assertEqual(len(history), 3)
        self.assertIsNone(converge(x, y, validate=lambda _:False)[0])
        self.assertIsNone(converge(x, parse("∀ k : Nat, k < 4 → k ≤ 5"),
                                   validate=lambda _:False)[0])


class Evidence(unittest.TestCase):
    def test_isolation(self):
        p = readers.packets({"body":"paper-secret"}, {"body":"lean-secret"})
        self.assertNotIn("paper-secret", json.dumps(p["lean"]))
        self.assertNotIn("lean-secret", json.dumps(p["alternative"]))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"reader.py"
            path.write_text("import json,sys\nr=json.load(sys.stdin)\n"
                            "print(json.dumps({'clauses':{k:r['role'] for k in r['fields']}}))\n")
            assessments = readers.assess([sys.executable, str(path)], p)
            self.assertEqual(len(assessments),5)
            self.assertEqual(readers.matrix(assessments)[0]["paper"],"paper")
            self.assertIsNone(assessments["scope"]["usage"])

    def test_context_binding_and_stale_history(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            claim = dict(id="a",file="paper.tex",line=1,kind="theorem",excerpt="Ordinary prose.")
            (root/"paper.tex").write_bytes(b"first")
            p = dict(tex=[dict(path="paper.tex",sha256=hashlib.sha256(b"first").hexdigest())])
            d = workflow.assess(root,p,claim,{},None,save=True)
            self.assertEqual(d["status"],"unresolved")
            self.assertTrue(workflow.assess(root,p,claim,{},None)["history"][0]["current"])
            (root/"paper.tex").write_bytes(b"second")
            p["tex"][0]["sha256"] = hashlib.sha256(b"second").hexdigest()
            self.assertFalse(workflow.assess(root,p,claim,{},None)["history"][0]["current"])

    def test_affected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            edges = [dict(claim="c",prerequisite="b"),dict(claim="b",prerequisite="a")]
            (root/"r").write_text(json.dumps(dict(dependencies=edges)))
            p = dict(reader="r", work={k:{} for k in "abcde"})
            p["work"]["e"]["checked_inputs"]={"X.lean":"stale"}
            self.assertEqual(project.affected(root,p,"a","X.lean"),list("abce"))

    def test_no_kernel_from_text(self):
        root = Path.cwd()
        c = dict(id="t", file="f", line=1, kind="theorem", excerpt="Then True.")
        r = dict(expected="T",statement=dict(sha256="old"))
        d = workflow.assess(root,{},c,{},r,sources=[dict(name="T",text="def T : Prop := True")])
        self.assertNotIn("kernel",d)
        with self.assertRaises(ValueError):
            workflow.enforce(d)
        with self.assertRaises(ValueError):
            kernel.header(["Statements.X\n#eval 1"])

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires Lean")
    def test_kernel_and_tamper(self):
        a = parse("∀ n : Nat, n < 4 → n ≤ 5")
        b = parse("∀ n : Nat, n < 3 → n ≤ 5")
        text, names = kernel.generate(0,a,b,compare(a,b))
        kernel.replay(kernel.header()+text, names)
        with self.assertRaises(ValueError):
            kernel.replay(kernel.header()+text.replace("(_v0 < 3)", "(_v0 < 4)"), names)
        text,names = kernel.generate(1,a,a,compare(a,a),"Target")
        with self.assertRaises(ValueError):
            kernel.replay(kernel.header()+"def Target : Prop := True\n"+text, names)
