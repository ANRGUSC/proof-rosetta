"""Produce standalone Lean certificates. No candidate proofs, caller tactics or model code."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

from audit_lean import axiom_report
from check_lean import select_lake
from . import document
from .language import from_english, render

THEORY = Path(__file__).with_name("Contract.lean").read_text(encoding="utf-8")
IDENT = re.compile(r"[a-zA-Z_][a-zA-Z0-9_']*(?:\.[a-zA-Z_][a-zA-Z0-9_']*)*")


def program_digest(program):
    return hashlib.sha256(program.encode()).hexdigest()


def header(modules=(), *, controlled=False):
    if not all(IDENT.fullmatch(m) for m in modules):
        raise ValueError("invalid module")
    return ("import Std\n" + "".join("import "+m+"\n" for m in sorted(set(modules))) +
            THEORY + (document.THEORY if controlled else "") + "\nopen RosettaContract\nset_option autoImplicit false\n")


def generate(i, left, right, report, expected=None, transport=None, *, controlled=False):
    """The checked readings come from re-parsing actual rendered sentences."""
    name = f"RCase{int(i)}"
    parts = [f"namespace {name}"]
    checks = []

    def prove(label, statement, proof):
        parts.append(f"theorem {label} : {statement} := {proof}\n#print axioms {label}")
        checks.append(name+"."+label)

    for key, c in (("paper", left), ("candidate", right)):
        reading = from_english(c.english())
        if reading != c:
            raise ValueError("round trip changed contract")
        parts.append(f"def {key} : Spec := {c.spec()}")
        prove(key+"Reading", f"close {key} = ({reading.lean()})", "rfl")
        if controlled:
            parts.append("set_option maxRecDepth 4096")
            rendered = document.theorem(c, key)
            if rendered:
                decl, proposition, proof = rendered
                parts.append(decl)
                prove(key+"Text", proposition, proof)
    if expected:
        if not IDENT.fullmatch(expected):
            raise ValueError("invalid locked target")
        if transport:
            script = ("by rw [candidateReading]; unfold _root_."+expected+"; "+
                      (transport[3:] if transport.startswith("by ") else "exact "+transport))
            prove("transport", f"close candidate ↔ _root_.{expected}", script)
        else:
            prove("locked", f"close candidate = _root_.{expected}", "rfl")
        for key, c in (("paper",left), ("lean",right)):
            vals = report.get("feasible",{}).get(key)
            if vals is not None and c.guards:
                args = [f"({int(x)} : {c.domain})" for x in vals]
                prove(key+"Input", render(c.guard,args,domain=c.domain), "by decide")
    if left.prefix != right.prefix:
        n = 0
        for a, b in zip(left.prefix, right.prefix):
            if a != b:
                break
            n += 1
        prove("drift", "¬ aligned paper candidate", "fun h => h"+" 0"*n)
    elif report["counterexamples"]:
        for j, w in enumerate(report["counterexamples"]):
            inputs = w["role"] == "inputs"
            vals = [f"({int(v)} : {left.domain})" for v in w["assignment"]]
            args = " ".join(vals)
            observe = lambda c: render(c.guard if inputs else c.output, vals, domain=c.domain)
            pair = f"({observe(left)} ↔ {observe(right)})"
            prove(f"witness{j}", f"¬ {pair}", "by decide")
            prove(f"drift{j}", "¬ aligned paper candidate",
                  f"fun h => witness{j} ((h {args}).{'1' if inputs else '2'})")
    else:
        eq = left.guards == right.guards and left.output == right.output
        binders = " ".join(left.slots)
        if eq:
            pr = ("fun " + binders + " => " if binders else "") + "⟨Iff.rfl, Iff.rfl⟩"
        else:
            def pair(field):
                return "("+" ↔ ".join(render(getattr(c, field), left.slots, domain=c.domain)
                                      for c in (left, right))+")"
            tactic = ("solve | rfl | omega | (rw [squareOrder]; omega) "
                      "| (rw [nonzeroProduct]; omega) | (rw [prodBefore]) "
                      "| (rw [productSign]) | (rw [squareResidue]) | (rw [upperDiv]) "
                      "| (rw [Nat.add_mod_right]) | (rw [powerDifference]) "
                      "| (rw [cubeOrder]; omega) | (rw [squaresPositive]) "
                      "| (exact iff_true_intro (remRange _ _)) "
                      "| (rw [Nat.div_lt_iff_lt_mul (by decide)]; grind) "
                      "| (rw [productBound, Nat.pow_two]) | (rw [Nat.mul_sub, Nat.sub_le_iff_le_add]; grind) "
                      "| (rw [sqSub, Nat.mul_add, Nat.mul_one]) "
                      "| (rw [Nat.add_mul, Nat.one_mul]; omega) "
                      "| (rw [natPowEq]; omega) | (rw [natPowLe]; omega) "
                      "| (rw [intSqEq]; omega) | (rw [scaleSquare]; grind) "
                      "| (rw [halfProduct]) | (rw [quotientFloor]) "
                      "| (rw [squareSumOrder]) | (rw [balancedSquare]; omega) "
                      "| (rw [lowerDiv]; grind) | (rw [quotientOffset]; split <;> omega) "
                      "| (rw [Int.emod_eq_emod_iff_emod_sub_eq_zero]) "
                      "| (rw [divisionPositive]; omega) | (rw [congruenceOne]; omega) "
                      "| (rw [startFactor]; (repeat rw [doubleFactor]); "
                      "apply positivePower; decide) "
                      "| (apply and_congr <;> first | omega | (apply scaledCongruence <;> first | decide | grind)) "
                      "| grind | (simp only [Nat.mul_comm] <;> omega) "
                      "| (simp only [Nat.mul_add, twicePairs] <;> grind)")
            guard = "rfl" if left.guards == right.guards else "simp only [and_true] <;> ("+tactic+")"
            pr = ("by\n  " + (f"intro {binders}\n  " if binders else "") +
                  f"change {pair('guard')} ∧ {pair('output')}\n  " +
                  f"constructor\n  · {guard}\n  · {tactic}")
        prove("agreement", "aligned paper candidate", pr)
        prove("bridge", "close paper ↔ close candidate", "sound agreement")
    parts.append(f"end {name}")
    return "\n".join(parts)+"\n", checks


class Rejection(ValueError):
    def __init__(self, output):
        self.lines = {int(n): err for n, err in re.findall(
            r"(?m)^<stdin>:(\d+):\d+: ((?:warning|error)(?:\([^)]*\))?:[^\n]*)", output)}
        super().__init__("Lean rejected certificate\n" + "\n".join(
            line for line in output.splitlines() if not line.startswith("'"))[:1800])


def replay(program, checks, package=None, timeout=180):
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", MATHLIB_NO_CACHE_ON_UPDATE="1")
    cmd = ["lean", "--stdin"]
    if package is not None:
        pin = (package/"lean-toolchain").read_text(encoding="utf-8-sig").strip()
        env["ELAN_TOOLCHAIN"] = pin
        cmd = [*select_lake(package, pin, env, sys.stderr, offline=True), "env", *cmd]
    p = subprocess.run(cmd, cwd=package, input=program, text=True, env=env,
                       capture_output=True, timeout=timeout)
    output = p.stdout+p.stderr
    if p.returncode or re.search(r"\b(?:error|warning)(?:\([^)]*\))?:", output):
        raise Rejection(output)
    names = ["RosettaContract.sound", *checks]
    return dict(sha256=program_digest(program),
                axioms={key: axiom_report(output, key) for key in names})
