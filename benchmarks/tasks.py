"""Only statements. See README for exact revisions and translations."""

def cases(seed=None):
    if seed is None:
        return [
            ("markov_shift", "(i j : Nat)", "i + (j + 1) = (i + 1) + j"),
            ("markov_weight", "(n : Nat) (hn : n < 5)", "n=0 ∨ n=1 ∨ n=2 ∨ n=3 ∨ n=4"),
            ("markov_class", "(i : Nat) (h : i < 4)", "i=0 ∨ i=1 ∨ i=2 ∨ i=3"),
            ("markov_positive", "(t n : Nat) (hn : 0 < n)", "0 < (t+1)*n"),
            ("tina_time", "(u s : Int) (hu : u ≤ s) (k : Nat)", "u - (k : Int) ≤ s"),
            ("tina_pair", "", "(0 : Fin 2) ≠ 1"),
            ("tina_step", "(m d : Nat)", "m + (d + 1) = m + d + 1"),
            ("tina_neg", "", "(0 : Int) ≠ -1"),
            ("mini_33", "(n : Nat) (h₀ : n < 398) (h₁ : (n * 7) % 398 = 1)", "n = 57"),
            ("mini_132", "", "2004 % 12 = 0"),
            ("mini_188", "", "Nat.gcd 180 168 = 12"),
            ("mini_335", "(n : Nat) (h₀ : n % 7 = 5)", "(5 * n) % 7 = 4"),
            ("mini_780", "(m x : Nat) (a : 10 ≤ m) (b : m ≤ 99) (c : 6*x % m = 1) (d : (x - 6^2) % m = 0)", "m = 43"),
            ("branch", "(p q : Prop) (h : p) (g : q)", "q ∧ p"),
            ("choice", "(p q : Prop) (h : p ∨ q)", "q ∨ p"),
            ("reverse", "(xs ys : List Nat)", "(xs ++ ys).reverse = ys.reverse ++ xs.reverse"),
            ("interleave", "(x y : Nat)", "(x+y)*(x+y) = x*x + 2*x*y + y*y"),
            ("complement", "(n m : Nat) (h : n ≤ m)", "n + (m - n) = m"),
        ]
    import random
    rng = random.Random(seed)
    out = []
    for i in range(3):
        a,b,c = rng.sample(range(3, 41), 3)
        out.extend([
            (f"engineering{i}", f"(n t : Nat) (h : {a}*n + {b} ≤ t)", f"n ≤ (t-{b})/{a}"),
            (f"probability{i}", f"(x y : Nat) (h : x+y ≤ {a*b})", f"{c}*x + {c}*y ≤ {a*b*c}"),
            (f"information{i}", f"(k : Nat) (h : k ≤ {a})", f"2^k ≤ (2:Nat)^{a}"),
            (f"optimization{i}", f"(x : Int)", f"0 ≤ (x - {a})*(x - {a})"),
            (f"algorithms{i}", f"(xs ys : List Nat) (h : xs.length = {b})", f"(xs ++ ys).length = {b} + ys.length"),
            (f"distributed{i}", f"(n f q : Nat) (hf : f ≤ {a}) (hn : n=3*f+1) (hq : q=2*f+1)", "n + f < 2*q"),
        ])
    return out


def transfer(seed):
    """Separate statement templates for a subsequent prospective test."""
    import random
    a,b,c,d = random.Random(seed).sample(range(5, 32), 4)
    return [
        ("sampling", f"(t n : Nat) (h : n*{a} ≤ t)", f"n ≤ t / {a}"),
        ("buffer", f"(x y : Nat) (h : x + {b} ≤ y)", f"x ≤ y - {b}"),
        ("prob_mass", f"(a b c : Nat) (h : a + b + c = {c*d})", f"a ≤ {c*d} ∧ b ≤ {c*d}"),
        ("prob_cond", f"(x y : Nat) (h : x ≤ y) (k : y ≤ {b})", f"x * {c} ≤ {b*c}"),
        ("codebooks", f"(n m : Nat) (h : m + {a} ≤ n)", f"{c}^m ≤ ({c}:Nat)^n"),
        ("kraft", f"(x y : Nat) (h : 2*x + y ≤ 2^{a})", f"x ≤ 2^{a-1}"),
        ("even_cost", "(x : Int)", f"0 ≤ ({a}*x - {b})^{2*d}"),
        ("quad_cost", "(x y : Int)", f"0 ≤ (x+y+{d})*(x+y+{d})"),
        ("queue", "(xs ys : List Nat)", f"(({a} :: xs) ++ ys).length = xs.length + ys.length + 1"),
        ("reverse_map", "(xs : List Nat)", f"(xs.map (· + {a})).reverse = xs.reverse.map (· + {a})"),
        ("replicas", f"(n f : Nat) (h : 2*f+{b} ≤ n)", "f < n - f"),
        ("delivery", f"(s r t : Nat) (h : r ≤ s + {c}) (h' : t ≤ r + {a})", f"t ≤ s + {c+a}"),
    ]
