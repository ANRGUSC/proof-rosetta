"""Deterministic mutation design, with labels fixed by construction and reviewed by Lean."""
import json
from pathlib import Path
import random


def mutations(seed=735091, count=240):
    # Boundary family inspired by Markov finite weight and TINA index bounds.
    rng = random.Random(seed)
    for k in rng.sample(range(4, 2000), count):
        p = "∀ n : Nat, "
        a, b = f"{k} ≤ n", f"n ≤ {k+9}"
        o = f"n < {k+10} ∧ {k-1} < n"
        h = a+" → "+b+" → "
        paper = (f"For every natural number n. Assume {k} is at most n. "
                 f"Assume n is at most {k+9}. Then (n is less than {k+10}) and ({k-1} is less than n).")
        for family, candidate in [
            ("drop", p+b+" → "+o),
            ("extra", p+h+f"n ≠ {k+4} → "+o),
            ("upper-open", p+a+f" → n < {k+9} → "+o),
            ("lower-open", p+f"{k} < n → "+b+" → "+o),
            ("empty", p+h+f"n < {k} → "+o),
            ("missing-conjunct", p+h+f"n < {k+10}"),
            ("endpoint", p+h+f"n ≤ {k+10} ∧ {k-1} < n"),
            ("converse", p+b+" → "+a+" ↔ "+o),
            ("domain", (p+h+o).replace("Nat", "Int")),
            ("quantifier", (p+h+o).replace("∀", "∃")),
            ("truncated", p+h+f"n - {k} ≤ 9"),
            ("tautology", p+h+"n = n"),
            ("stronger", p+h+f"n < {k+9} ∧ {k-1} < n"),
        ]:
            yield dict(family=family, paper=paper, reference=p+h+o, candidate=candidate, drift=True)
        for family, candidate in [
            ("alpha", (p+h+o).replace("n", "t")),
            ("reverse", p+f"n ≥ {k} → {k+9} ≥ n → {k+10} > n ∧ n > {k-1}"),
            ("swap", p+b+" → "+a+" → "+o),
            ("redundant", p+a+" → "+h+o),
            ("commute", p+h+f"{k-1} < n ∧ n < {k+10}"),
        ]:
            yield dict(family=family, paper=paper, reference=p+h+o, candidate=candidate, drift=False)


def transfer(seed=692037, count=96):
    # New dependency, scaling, divisibility and signed-offset families. No shared source statements.
    rng = random.Random(seed)
    for k in rng.sample(range(2000, 8000), count):
        q = "∀ x : Nat, ∃ y : Nat, "
        add = f"y = x + {k}"
        mul = f"y = {k} * x"
        s = "∀ x : Int, ∀ y : Int, "
        h = f"x + {k} ≤ y → "
        o = f"x ≤ y - {k}"
        for family, ref, bad, good in [
            ("uniform-witness", q+add, "∃ y : Nat, ∀ x : Nat, "+add, q+f"{k} + x = y"),
            ("multiply", q+mul, q+f"y = {k+1} * x", q+f"x * {k} = y"),
            ("signed-gap", s+h+o, s+h+f"x ≤ y - {k-1}", s+h+f"y - {k} ≥ x"),
            ("residue", f"∀ x : Nat, x % {k} = 1 → x ≠ 0",
             f"∀ x : Nat, x % {k} = 2 → x ≠ 0", f"∀ x : Nat, 1 = x % {k} → 0 ≠ x"),
            ("denominator", f"∀ x : Nat, {k} / x = 0 → x ≠ 1",
             f"∀ x : Nat, 0 < x → {k} / x = 0 → x ≠ 1", f"∀ x : Nat, 0 = {k} / x → 1 ≠ x"),
        ]:
            for drift, cand in [(True, bad), (False, good)]:
                yield dict(family=family, reference=ref, candidate=cand, drift=drift)


def historical():
    # Development adaptations only. See ../README.md and ../LICENSE-miniF2F.
    for name, ref, old, new in [
        ("markov_shift", "∀ i j : Nat, i + (j + 1) = (i + 1) + j", "= (i", "≤ (i"),
        ("markov_weight", "∀ n : Nat, n < 5 → n=0 ∨ n=1 ∨ n=2 ∨ n=3 ∨ n=4", "< 5", "< 4"),
        ("markov_class", "∀ i : Nat, i < 4 → i=0 ∨ i=1 ∨ i=2 ∨ i=3", " ∨ i=3", ""),
        ("markov_positive", "∀ t n : Nat, 0 < n → 0 < (t+1)*n", "0 < n", "1 < n"),
        ("tina_time", "∀ u s k : Int, u ≤ s → 0 ≤ k → u - k ≤ s", "0 ≤ k", "0 < k"),
        ("tina_step", "∀ m d : Nat, m + (d + 1) = m + d + 1", "d + 1)", "d + 2)"),
        ("mini_33", "∀ n : Nat, n < 398 → (n * 7) % 398 = 1 → n = 57", "398 →", "57 →"),
        ("mini_132", "2004 % 12 = 0", "12", "13"),
        ("mini_335", "∀ n : Nat, n % 7 = 5 → (5 * n) % 7 = 4", "7 = 5", "7 = 3"),
        ("mini_780", "∀ m x : Nat, 10 ≤ m → m ≤ 99 → 6*x % m = 1 → (x - 6^2) % m = 0 → m = 43",
         "m = 43", "m ≤ 43"),
    ]:
        if name == "markov_shift":
            # Two identities are extensionally true. Change a constant for a real counterexample.
            old, new = "(j + 1)", "(j + 2)"
        yield dict(family=name, reference=ref, candidate=ref.replace(old, new), drift=True)
        yield dict(family=name, reference=ref, candidate=ref, drift=False)


def blind():
    return json.loads(Path(__file__).with_name("challenge.json").read_bytes())


def prospective():
    return json.loads(Path(__file__).with_name("prospective.json").read_bytes())


def hard():
    return json.loads(Path(__file__).with_name("hard-blind.json").read_bytes())
