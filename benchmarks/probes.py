"""Public-library development controls. No proofs or premise answer keys."""
def cases():
    return [
        ("ga", "(x y z : Nat)", "Nat.gcd (x+1) (y*z) ∣ (x+1)"),
        ("gb", "(a b : Nat)", "Nat.gcd (a+2) b = Nat.gcd b (a+2)"),
        ("gc", "(a b : Nat)", "a ∣ Nat.lcm a (b+3)"),
        ("gd", "(a b c : Nat) (h : a ∣ b) (k : a ∣ c)", "a ∣ Nat.gcd b c"),
        ("na", "(m n : Nat)", "(m+1)^n * (m+1)^2 = (m+1)^(n+2)"),
        ("nb", "(m n k : Nat)", "(m * (n+1))^k = m^k * (n+1)^k"),
        ("nc", "(n m k : Nat) (hn : 0 < n) (h : m < k)", "n * m < n * k"),
        ("nd", "(x y : Nat) (h : x > 0)", "y % (x+1) < x+1"),
        ("ia", "(x y : Int)", "0 ≤ (x - 2*y)^2"),
        ("ib", "(x y z : Int)", "(x+y) * z = z*x + z*y"),
        ("la", "(xs ys : List Nat)", "(xs ++ ys).reverse.reverse = xs ++ ys"),
        ("lb", "(n : Nat) (xs ys : List Nat)", "(xs ++ ys).take n ++ (xs ++ ys).drop n = xs ++ ys"),
        ("lc", "(xs ys : List Nat)", "(xs ++ ys).length = ys.length + xs.length"),
        ("ld", "(xs : List Nat) (x : Nat) (h : x ∈ xs.reverse)", "x ∈ xs"),
        ("le", "(xs : List Nat) (f : Nat → Nat)", "(xs.map f).length = xs.length"),
        ("lf", "(xs : List Nat) (n : Nat)", "(xs.drop n).length = xs.length - n"),
        ("lg", "(xs ys : List Nat) (f : Nat → Nat)", "(xs ++ ys).map f = xs.map f ++ ys.map f"),
        ("lh", "(xs : List Nat) (n m : Nat)", "(xs.drop n).drop m = xs.drop (n+m)"),
        ("li", "(xs : List Nat) (n : Nat)", "(xs.take n).length ≤ n"),
        ("lj", "(xs : List Nat) (f g : Nat → Nat)", "(xs.map f).map g = xs.map (g ∘ f)"),
    ]
