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
    def test_research_profile(self):
        from correspondence import cme
        claim = dict(kind="theorem", excerpt="Use the previous model.")
        text = "For every real x ((square of x) equals (x times x))"
        item = cme.reading(claim, dict(cme=text, cme_profile="research"))
        self.assertEqual(item["profile"], "research")
        self.assertEqual(item["text"], "( For every real x ( ( square of x ) equals ( x times x ) ) )")
        for malformed in [text+")", text[:-1], "x; run", 'x"']:
            with self.assertRaises(ValueError):
                cme.reading(claim, dict(cme=malformed, cme_profile="research"))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            lock=root/"lake-manifest.json"
            for rev in [cme.REV, cme.RESEARCH_REV]:
                lock.write_text(json.dumps(dict(packages=[dict(name="rosettaMath",rev=rev,
                    url="https://github.com/ANRGUSC/constrained-math-english.git")])))
                if rev == cme.REV:
                    with self.assertRaises(ValueError):
                        cme.declaration(item,"Example",root)
            program=cme.declaration(item,"Example",root)
            self.assertIn("RosettaMath.Research.readExact",program)
            with self.assertRaises(ValueError):
                cme.declaration(dict(item,text=text),"Example",root)

    @unittest.skipUnless(os.getenv("CME_ROOT"), "requires the built companion")
    def test_research_lean(self):
        import subprocess
        from correspondence import cme
        text = "For every real x (Let f be (Map y to (square of y)) ((derivative of f at x) equals (2 times x)))"
        item = cme.reading(dict(kind="theorem", excerpt="Differentiate the square."),
                           dict(cme=text, cme_profile="research"))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"lake-manifest.json").write_text(json.dumps(dict(packages=[
                dict(name="rosettaMath", rev=cme.RESEARCH_REV,
                     url="https://github.com/ANRGUSC/constrained-math-english.git")])))
            source = cme.declaration(item, "Square", root)
            source += "\nexample : RosettaSource.Square = (∀ x : ℝ, deriv (fun y : ℝ => y^2) x = 2*x) := by rfl\n"
            subprocess.run(["lake", "env", "lean", "--stdin"], input=source,
                           text=True, check=True, cwd=os.environ["CME_ROOT"])

    def test_intermediate_readings(self):
        from correspondence import cme
        claim = dict(kind="theorem", excerpt=r"\[\forall n \in \mathbb{N}, n+1\leq 4 \implies n < 4\]")
        item = cme.reading(claim, {"cme": "Then False."})
        self.assertEqual(item["origin"], "manuscript")
        self.assertIn(from_tex(claim["excerpt"]).lean(), cme.declaration(item, "Test", None))
        claim["excerpt"] = "For finite sets under the earlier assumptions."
        self.assertIsNone(cme.reading(claim, {}))
        with self.assertRaises(ValueError):
            cme.reading(claim, {"cme": 'x"\n#eval 1'})
        text = "For every real x (x equals x)"
        item = cme.reading(claim, {"cme": text})
        self.assertEqual(item["origin"], "translation")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            lock = root / "lake-manifest.json"
            lock.write_text('{"packages":[]}')
            with self.assertRaises(ValueError):
                cme.declaration(item, "Test", root)
            lock.write_text(json.dumps(dict(packages=[dict(name="rosettaMath", rev=cme.REV,
                url="https://github.com/ANRGUSC/constrained-math-english.git")])))
            program = cme.declaration(item, "Test", root)
            self.assertIn('RosettaMath.normalize "' + text + '"', program)
            self.assertIn(".get (by rfl)", program)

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


class TrustBoundary(unittest.TestCase):
    def test_context(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tex = (r"Throughout assume positive radii." "\n" r"\label{eq:base} x=1" "\n"
                   r"\begin{theorem}\label{th}Use \eqref{eq:base} and \ref{missing}.\end{theorem}")
            (root/"p.tex").write_text(tex)
            p = dict(tex=[dict(path="p.tex",sha256=hashlib.sha256(tex.encode()).hexdigest())],
                     environments=["theorem"])
            c, = atlas.manuscript_claims(root,p)
            d = workflow.assess(root,p,c,{},None)
            self.assertEqual(d["context"]["missing_or_ambiguous"],["missing"])
            self.assertEqual([a["line"] for a in d["context"]["anchors"]],[1,2])
            self.assertFalse(d["controlled_match"])

    def test_transport(self):
        from correspondence.transport import adapt
        src = parse("∀ n k : Nat, n < k")
        c,proof = adapt(src, "∀ k n : Nat, n < k")
        self.assertEqual(src,c)
        self.assertIn("fun h",proof)
        other,proof = adapt(src,"∃ k : Nat, ∀ n : Nat, n < k")
        self.assertIsNone(proof)
        self.assertNotEqual(src,other)
        c,proof = adapt(src,"∀ k : Nat, 0 < k → ∃ n : Nat, n < k")
        self.assertIn("moveWitness",proof)
        self.assertEqual(c,parse("∀ k : Nat, ∃ n : Nat, 0 < k → n < k"))
        with self.assertRaises(ValueError):
            adapt(src,"∀ k : Nat, n < k → ∃ n : Nat, n < k")

    def test_unsupported_never_proved(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            c=dict(id="q",line=1,kind="theorem",file="q",excerpt="Then True.")
            d=workflow.assess(root,{},c,{},None)
            self.assertFalse(d["controlled_match"])
            self.assertEqual(d["status"],"unresolved")
            self.assertNotIn("kernel",d)

    def test_scope_formatter(self):
        tree=["For every","x0",["term",0,"Type"],["Assume","h1",["term",1,"P x0"],
              ["Both",["term",2,"Q x0"],["Not",["term",3,"R x0"]]]]]
        self.assertEqual(workflow.describe(tree),
                         "For every x0 : Type\n  Assume h1 : P x0\n    Both\n      Q x0\n      Not\n        R x0")

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires Lean")
    def test_polymorphic_scope_in_audit_query(self):
        import subprocess
        import audit_lean
        source = """import Lean
def Hard : Prop := ∀ (α : Type) (x : α), x = x → ∃ y : α, let t := y; t = x ∧ (True ↔ ¬False)
namespace _ProofAtlasBatch_0_statement
""" + audit_lean.STATEMENT_QUERY.replace("__LOCAL__", "[]").replace(
            "__ROOT__", '"Hard"').replace("__DEFAULTS__", "[]") + "\nend _ProofAtlasBatch_0_statement\n"
        p = subprocess.run(["lean","--stdin"],input=source,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        r,_ = audit_lean._parse_statement_record_output(p.stdout,"Main.lean","Hard",{})
        reading = workflow.describe(r["scope_tree"])
        for key in ("For every", "Assume", "There exists", "Define", "Both", "If and only if","Not"):
            self.assertIn(key, reading)


class DocumentEvidence(unittest.TestCase):
    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires Lean")
    def test_unique_arithmetic_domain(self):
        p = kernel.header(controlled=True) + """
open Controlled
def closed (z : Bool) : Document :=
  ⟨z, [], [], .cmp .eq (.bin .minus (.lit 0) (.lit 1)) (.lit 0)⟩
example : (closed true).text = (closed false).text := rfl
example : (closed true).wellFormed = false := rfl
example : (closed false).valid := ⟨by decide, rfl⟩
theorem uniqueReading {s : String} {p q : Spec} (a : denotes s p) (b : denotes s q) :
    p = q := Controlled.unambiguous a b
#print axioms uniqueReading
"""
        kernel.replay(p,["uniqueReading"])

    def test_only_complete_canonical_text_receives_exact_label(self):
        from correspondence import document
        a = parse("∀ n : Nat, n = 4")
        self.assertIn("Controlled.denotes", document.theorem(a,"paper")[1])
        self.assertIsNone(document.encode(parse("∀ count : Nat, count = 4")))
        self.assertIsNone(document.encode(parse("∀ _n : Nat, _n = 4")))
        self.assertEqual(document.encode(from_english(a.english())),document.encode(a))

    def test_changed_printed_form_loses_cache(self):
        a = parse("∀ n : Nat, n ≤ 4")
        d = compare(a,a)
        lib = "Statements.T"
        snippet, names = kernel.generate(0,a,a,d,"T",controlled=True)
        p = kernel.header([lib],controlled=True) + snippet
        d["kernel"] = dict(program=p,sha256=kernel.program_digest(p),toolchain="t",
                           relation="aligned",axioms={k:[] for k in ["RosettaContract.sound",*names]})
        def verify():
            return workflow.bound_kernel(d,[dict(name="T",file="Statements/T.lean")],
                                         dict(expected="T"),dict(toolchain="t"),a,a,None)
        self.assertTrue(verify())
        d["kernel"]["program"] = p.replace("is at most 4", "is at most 5")
        d["kernel"]["sha256"] = kernel.program_digest(d["kernel"]["program"])
        self.assertIsNone(verify())

    def test_automatic_match_does_not_collapse_truth(self):
        from unittest.mock import patch
        c = dict(id="t",file="p",line=1,kind="theorem",
                 excerpt=parse("∀ n k : Nat, 0 < k → n % k < k ∨ k = 0").english())
        a = dict(expected="T",statement=dict(sha256="a"))
        mock = dict(kernel=dict(relation="aligned",axioms={"RCase0.paperText":[]}))
        with patch.object(workflow,"certify",return_value=mock):
            r = workflow.assess(Path.cwd(),{},c,{},a,check=True,sources=[
                dict(name="T",text="def T : Prop := ∀ n k : Nat, 0 < k → True")])
        self.assertEqual(r["text_witness"],"exact")
        self.assertEqual(r["status"],"aligned")
        self.assertFalse(r["controlled_match"])

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires Lean")
    def test_reject_word_or_interpretation_change(self):
        contracts = [
            "∀ n : Nat, ∃ m : Nat, m > n ∧ m = n+1",
            "∀ i j : Int, i ≠ 0 → j / i ≤ (i + j) ↔ ¬ (i^2 < -j)",
            "∀ n : Nat, (n%4 = 3 ∨ n=0) → n-2≥0",
        ]
        p, decls = kernel.header(controlled=True), []
        for i,s in enumerate(contracts):
            a = parse(s)
            snippet,names = kernel.generate(i,a,a,compare(a,a),controlled=True)
            p += snippet
            decls.extend(names)
        result = kernel.replay(p,decls)
        self.assertLessEqual(set(result["axioms"]["RCase0.paperText"]),
                             {"propext","Quot.sound","Classical.choice"})
        # First corruption edits only the English. Second edits both English and the
        # document proposal, leaving an incompatible mathematical meaning.
        wrong = p.replace("m is greater than n","m is less than n",1)
        altered = wrong.replace(".cmp .gt",".cmp .lt",1)
        self.assertNotEqual(wrong,p)
        self.assertNotEqual(wrong,altered)
        for corrupt in (wrong, altered):
            with self.assertRaises(kernel.Rejection):
                kernel.replay(corrupt,decls)

    def test_affine_pell_lift(self):
        from correspondence.compare import quadratic_forms
        # A different form and discriminant. No witness coordinates occur as constants.
        x = parse("∀ x y z : Int, (2*x + 3*y)^2 ≤ 13*z^2")
        y = parse("∀ x y z : Int, (2*x + 3*y)^2 ≤ 13*z^2 + 1")
        self.assertTrue(any((2*a+3*b)**2-13*c**2 == 1 and c > 0
                            for a,b,c in quadratic_forms(x,y)))
        x = parse("∀ x y z : Int, (5*x + 6*y)^2 ≤ 61*z^2")
        y = parse("∀ x y z : Int, (5*x + 6*y)^2 ≤ 61*z^2 + 1")
        evidence = compare(x,y)["counterexamples"][0]
        self.assertIn("continued fraction",evidence["method"])
        a,b,c = evidence["assignment"]
        self.assertEqual((5*a+6*b)**2-61*c*c,1)


class DomainBridges(unittest.TestCase):
    def test_initial_universals(self):
        from correspondence.transport import adapt
        a = parse("∀ u v : Nat, ∃ k : Nat, k=u+v")
        b,proof = adapt(a,"∀ v u : Nat, ∃ k : Nat, k=u+v")
        self.assertEqual(a,b)
        self.assertIn("_v1 _v0",proof)
        _,proof = adapt(a,"∀ k v : Nat, ∃ u : Nat, k=u+v")
        self.assertIsNone(proof)

    def test_negative_assumption(self):
        a = parse("∀ a : Nat, a < 3")
        b = parse("∀ b : Int, b < 3")
        d = compare(a,b)
        self.assertEqual(d["negative_input"], [-1])
        self.assertFalse(kernel.try_domain(d))
        c = parse("∀ b : Int, 0 ≤ b → b < 3")
        self.assertTrue(kernel.try_domain(compare(a,c)))
        self.assertFalse(kernel.try_domain(compare(a,parse("∃ b : Int, b < 3"))))

    def test_cannot_ignore_in_domain_drift(self):
        a = parse("∀ n : Nat, 0 < n → n ≤ 1")
        b = parse("∀ n : Nat, 0 < n → False")
        d = compare(a,b)
        self.assertFalse(kernel.try_domain(d))
        self.assertEqual([w["assignment"] for w in d["counterexamples"]],[[0],[1]])

    def test_recover_stops_on_repeat_and_replans(self):
        from unittest.mock import patch
        from auto_prove import recover_controlled
        item = dict(binding=dict(statement="abc"),proposal="new")
        start = dict(selected=["x"],blocked=dict(x="correspondence discrepancy"),correspondence=dict(x=item))
        with patch("correspondence.project.repair",return_value=["x"]) as go, patch("auto_prove.plan",return_value=start):
            after, changes = recover_controlled(Path.cwd(),[],start)
        self.assertEqual(after,start)
        self.assertEqual(len(changes),1)
        go.assert_called_once_with(Path.cwd(),"x",automatic_scope={"x"})

    @unittest.skipUnless(os.getenv("ELAN_TOOLCHAIN"), "requires Lean")
    def test_checked_domain_lifts_and_nonmembership(self):
        doc, decls = kernel.header(), []
        a = parse("∀ n : Nat, 0 < n → n ≤ 1")
        for i,s in enumerate(("∀ n : Nat, 0 < n → n = 1",
                              "∀ n : Int, 0 < n → n ≤ 1",
                              "∀ n : Int, n ≤ 1")):
            b = parse(s)
            d = compare(a,b)
            snippet, names = kernel.generate(i,a,b,d,domain=kernel.try_domain(d))
            doc += snippet
            decls += names
        reports = kernel.replay(doc,decls)["axioms"]
        for name in ("RCase0.drift0","RCase0.restrictedBridge","RCase1.restrictedBridge","RCase2.negativeInput"):
            self.assertIn(name,reports)

    def test_admissible_domain_requires_policy_and_proof(self):
        result = dict(origin="controlled manuscript",status="separated",claim="t",
                      agrees_on_domain=True,kernel={"axioms":{"RCase0.restrictedBridge":[]}})
        with self.assertRaises(ValueError):
            workflow.enforce(result)
        result["domain_policy"] = True
        workflow.enforce(result)
        self.assertFalse(workflow.disputed(result))
        self.assertEqual(result["status"],"separated")
        for bad in (dict(kernel={}),dict(origin="independent interpretation"),
                    dict(agrees_on_domain=False),dict(domain_policy=False)):
            with self.assertRaises(ValueError):
                workflow.enforce({**result,**bad})


class IndependentExport(unittest.TestCase):
    def test_bare_names_or_unrelated_declarations_are_not_proofs(self):
        from verify_ci import check_export
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/"proofs.ndjson"
            roots = b'{"in":1,"str":{"pre":0,"str":"Scope"}}\n{"in":2,"str":{"pre":1,"str":"lemma"}}\n'
            f.write_bytes(roots+b'{"axiom":{"name":2,"type":18}}\n')
            with self.assertRaises(ValueError):
                check_export(f, ["Scope.lemma"])
            f.write_bytes(roots+b'{"thm":{"name":2,"type":18,"value":19}}\n')
            with self.assertRaises(ValueError):
                check_export(f, ["Scope.lemma","Scope.other"])
            self.assertEqual(check_export(f,["Scope.lemma"]),hashlib.sha256(f.read_bytes()).hexdigest())

    def test_lake_failure_and_export_tamper_fail_closed(self):
        import subprocess
        import verify_ci
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            def export(package,modules,declarations,path,env,lake):
                path.write_bytes(b'{"in":1,"str":{"pre":0,"str":"root"}}\n'
                                 b'{"thm":{"name":1,"type":2,"value":3}}\n')
                return verify_ci.check_export(path,declarations)
            for failure in ("rejected","tampered"):
                def launch(cmd,**kw):
                    self.assertEqual(cmd[:3],["lake","check","--paranoid"])
                    self.assertTrue(cmd[3].startswith("--from-export="))
                    if failure == "tampered":
                        path = Path(cmd[3].split("=",1)[1])
                        path.write_bytes(path.read_bytes()+b"\n")
                    return subprocess.CompletedProcess(cmd,int(failure=="rejected"),b"diagnostic")
                receipt = {}
                with patch.object(verify_ci,"export_checked_roots",side_effect=export), \
                     patch.object(verify_ci.subprocess,"run",side_effect=launch):
                    with self.assertRaises(ValueError):
                        verify_ci.run_lake_paranoid(Path(tmp),["Solution"],"v4.36.0",{},["lake"],
                                                    declarations=["root"],receipt=receipt)
                self.assertNotIn("paranoid_export",receipt)
