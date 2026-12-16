"""Search for disagreements in both projections. A failed search never establishes equality."""
import hashlib
import itertools
import random
from math import isqrt
from .language import nodes, render


def evaluate(t, env, domain):
    op = t[0]
    if op == "var":
        return env[t[1]]
    if op == "num":
        return t[1]
    if op in ("True", "False"):
        return op == "True"
    a = evaluate(t[1], env, domain)
    if op == "neg":
        return -a
    if op == "¬":
        return not a
    b = evaluate(t[2], env, domain)
    if op == "-":
        return a-b if domain == "Int" else max(0, a-b)
    if op == "/":
        return 0 if b == 0 else (a // abs(b)) * (1 if b > 0 else -1)
    if op == "%":
        return a % abs(b) if b else a
    if op in ("*", "^"):
        if (a.bit_length() * b if op == "^" else a.bit_length()+b.bit_length()) > 8192:
            raise ValueError("arithmetic budget exceeded")
        return a**b if op == "^" else a*b
    return {"+": a+b, "=": a == b, "≠": a != b, "≤": a <= b, "<": a < b, ">": a > b,
            "≥": a >= b, "∧": a and b, "∨": a or b, "→": not a or b, "↔": a == b}[op]


def samples(left, right, budget):
    n = len(left.prefix)
    if not n:
        yield ()
        return
    small = [0, 1, 2, 3] + ([-1, -2] if left.domain == "Int" else [])
    values = set(small)
    for c in (left, right):
        for t in nodes(("∧", c.guard, c.output)):
            if t[0] == "num":
                for k in (t[1]-1, t[1], t[1]+1):
                    if k >= 0:
                        values.add(k)
                    if left.domain == "Int":
                        values.add(-k)
    values = sorted(values, key=lambda k: (abs(k), k))
    grid = itertools.islice(itertools.product(small, repeat=n), budget//3)
    seed = hashlib.sha256((left.lean()+"\n"+right.lean()).encode()).digest()
    rng = random.Random(int.from_bytes(seed, "big"))
    edges = itertools.chain(((k,)*n for k in values),
                            (tuple(k if i == j else base for i in range(n))
                             for k in values for base in (0, 1) for j in range(n)))
    fuzz = (tuple(rng.choice(values) if rng.random() < .85 else rng.randrange(10000)
                  for _ in range(n)) for _ in range(budget))
    seen = set()
    for e in itertools.chain(grid, itertools.islice(edges, budget//3), fuzz):
        if e not in seen:
            seen.add(e)
            yield e
            if len(seen) >= budget:
                return


def roots(left, right):
    """Probe algebraic slices. Exact interpolation proposes roots, replay handles non-polynomials."""
    n = len(left.slots)
    if not 1 <= n <= 4:
        return
    terms = set(t for c in (left, right) for t in nodes(("∧", c.guard, c.output)))
    values = {0, 1} | {t[1] for t in terms if t[0] == "num"}
    if left.domain == "Int":
        values |= {-v for v in values}
    for op, a, b in sorted(t for t in terms if t[0] in ("=", "≠", "≤", "<", ">", "≥")):
        for i in range(n):
            if ("var", i) not in set(nodes(a)) | set(nodes(b)):
                continue
            for v in sorted(values)[:48]:
                env = [v]*n
                def f(x):
                    env[i] = x
                    return evaluate(a, env, left.domain) - evaluate(b, env, left.domain)
                c, f1, f2 = f(0), f(1), f(2)
                u = (f2 - 2*f1 + c)//2
                w = f1 - c - u
                if u:
                    det = w*w - 4*u*c
                    if det < 0:
                        continue
                    candidates = [(-w+sign*isqrt(det))//(2*u) for sign in (-1, 1)]
                else:
                    candidates = [-c//w] if w else []
                for x in candidates:
                    for k in (x, x-1, x+1):
                        if k >= 0 or left.domain == "Int":
                            env[i] = k
                            yield tuple(env)


def convergents(d):
    """Rational approximations to sqrt(d), including Pell solutions when affordable."""
    a = root = isqrt(d)
    if a*a == d:
        return
    m, q = 0, 1
    p0, p1, q0, q1 = 0, 1, 1, 0
    for _ in range(96):
        p0, p1 = p1, a*p1 + p0
        q0, q1 = q1, a*q1 + q0
        if p1.bit_length() > 120:
            return
        yield p1, q1
        m = a*q - m
        q = (d - m*m)//q
        a = (root + m)//q


def quadratic_forms(left, right):
    """Lift close rational approximants through affine squares, solving two coordinates by gcd."""
    from math import gcd
    n = len(left.slots)
    if n < 2:
        return
    terms = set(t for c in (left,right) for t in nodes(("∧", c.guard, c.output)))
    squares = sorted(t[1] for t in terms if t[0] == "^" and t[2] == ("num",2))
    scales = set()
    for t in terms:
        if t[0] == "*":
            for a,b in ((t[1], t[2]), (t[2], t[1])):
                if (a[0] == "num" and b[0] == "^" and b[1][0] == "var"
                        and b[2] == ("num",2)):
                    scales.add((a[1],b[1][1]))
    for d, z in sorted(scales):
        for s in squares:
            if ("var",z) in set(nodes(s)) or any(t[0] in ("^","/","%") for t in nodes(s)):
                continue
            # Probes are proposals only. The original terms are evaluated on every candidate.
            offset = evaluate(s, [0]*n, left.domain)
            coeff = [evaluate(s, [int(i == j) for i in range(n)], left.domain)-offset for j in range(n)]
            for p,q in convergents(d):
                for i,a in enumerate(coeff):
                    if a <= 0:
                        continue
                    for j,b in enumerate(coeff):
                        if j == z or i == j or b < 0:
                            continue
                        g = gcd(a,b)
                        if (p-offset) % g:
                            continue
                        modulus = a//g
                        y = (((p-offset)//g) * pow(b//g, -1, modulus)) % modulus if modulus > 1 else 0
                        x = (p-offset-b*y)//a
                        if x < 0 and left.domain == "Nat":
                            continue
                        e = [0]*n
                        e[i],e[j],e[z] = x,y,q
                        yield tuple(e)
                    if (p-offset) % a == 0 and (p >= offset or left.domain == "Int"):
                        e = [0]*n
                        e[i],e[z] = (p-offset)//a,q
                        yield tuple(e)


def solve(left, right, timeout):
    """Untrusted Z3 answers. Replay models with Lean arithmetic, including ediv/emod at zero."""
    import z3
    xs = [z3.Int(x) for x in left.slots]

    def trans(t):
        op = t[0]
        if op == "num":
            return z3.IntVal(t[1])
        if op == "var":
            return xs[t[1]]
        if op in ("True", "False"):
            return z3.BoolVal(op == "True")
        a = trans(t[1])
        if op == "¬":
            return z3.Not(a)
        if op == "neg":
            return -a
        b = trans(t[2])
        if op == "-":
            return z3.If(a < b, 0, a-b) if left.domain == "Nat" else a-b
        if op == "/":
            return z3.If(b == 0, 0, a/b)
        if op == "%":
            return z3.If(b == 0, a, a % b)
        if op == "^":
            v = z3.IntVal(1)
            for _ in range(t[2][1]):
                v = v*a
            return v
        import operator
        return {"+": operator.add, "*": operator.mul, "=": operator.eq, "↔": operator.eq,
                "≠": operator.ne, "<": operator.lt, "≤": operator.le, ">": operator.gt,
                "≥": operator.ge, "∧": z3.And, "∨": z3.Or, "→": z3.Implies}[op](a, b)

    report = {}
    for field, a, b in (("inputs", trans(left.guard), trans(right.guard)),
                        ("output", trans(left.output), trans(right.output))):
        queries = [(field+"-paper", z3.And(a, z3.Not(b))), (field+"-lean", z3.And(b, z3.Not(a)))]
        if field == "inputs":
            queries.extend([("paper-feasible", a), ("lean-feasible", b)])
        for name, query in queries:
            solver = z3.Solver()
            solver.set(timeout=timeout, random_seed=0)
            if left.domain == "Nat":
                solver.add(*[x >= 0 for x in xs])
            solver.add(query)
            status = solver.check()
            report[name] = {"status": str(status)}
            if status == z3.sat:
                m = solver.model()
                report[name]["assignment"] = [m.eval(x, model_completion=True).as_long() for x in xs]
    return report


def norm(t, domain):
    """Conservative structural key. Preserve observations even when all outcomes are true."""
    op = t[0]
    if len(t) == 1 or op in ("var", "num"):
        return t
    args = [norm(x, domain) for x in t[1:]]
    if op in (">", "≥"):
        op = {">": "<", "≥": "≤"}[op]
        args.reverse()
    if op == "¬" and args[0][0] in ("<", "≤", "=", "≠"):
        a, x, y = args[0]
        op = {"<": "≤", "≤": "<", "=": "≠", "≠": "="}[a]
        args = [y, x]
    if op in ("+", "*", "∧", "∨"):
        terms = [item for a in args for item in (a[1:] if a[0] == op else [a])]
        unit = {"+": ("num", 0), "*": ("num", 1), "∧": ("True",), "∨": ("False",)}[op]
        terms = [a for a in terms if a != unit] or [unit]
        if op in ("∧", "∨"):
            terms = set(terms)
        return (op, *sorted(terms)) if len(terms) > 1 else next(iter(terms))
    if op in ("=", "≠", "↔"):
        args.sort()
    # x < y is x + 1 ≤ y in both supported domains.
    if op == "<":
        return ("≤", norm(("+", t[1] if t[0] == "<" else t[2], ("num", 1)), domain),
                args[1]) if t[0] in ("<", ">") else (op, *args)
    return (op, *args)


def risks(c):
    items = []
    terms = list(nodes(("∧", c.guard, c.output)))
    used = {t[1] for t in terms if t[0] == "var"}
    for i, name in enumerate(c.names):
        if i not in used:
            items.append("unused binder " + name)
    for t in terms:
        if t[0] in ("/", "%") and not (t[2][0] == "num" and t[2][1] > 0):
            items.append("zero divisor convention in " + render(t, c.names))
        if t[0] == "-" and c.domain == "Nat":
            items.append("truncated subtraction in " + render(t, c.names))
    if c.output in c.guards:
        items.append("conclusion assumed directly")
    if c.output == ("True",) or (c.output[0] in ("=", "≤", "≥", "↔") and c.output[1] == c.output[2]):
        items.append("trivial conclusion")
    return list(dict.fromkeys(items))


def compare(left, right, *, budget=144, smt=False, timeout=200):
    clauses = []
    for kind, a, b in (("binders", list(left.prefix), list(right.prefix)),
                       ("inputs", render(left.guard, left.names), render(right.guard, right.names)),
                       ("output", render(left.output, left.names), render(right.output, right.names))):
        clauses.append(dict(role=kind, paper=a, lean=b))
    report = dict(clauses=clauses, concerns={"paper": risks(left), "lean": risks(right)},
                  counterexamples=[], tested=0, feasible={}, diagnostics=[])
    if left.prefix != right.prefix:
        report.update(status="different", diagnostics=["quantifier order, count or domain changed"])
        if (len(left.prefix) == len(right.prefix) and left.domain != right.domain and
                all(q == "∀" for q,_ in left.prefix+right.prefix)):
            signed = left if left.domain == "Int" else right
            report["natural_extension"] = "paper" if signed == right else "candidate"
            for vals in itertools.islice(itertools.product((0,1,2,-1), repeat=len(signed.prefix)), budget*4):
                if min(vals) >= 0:
                    continue
                report["tested"] += 1
                if evaluate(signed.guard,vals,"Int"):
                    report["negative_input"] = list(vals)
                    break
        return report
    same = left.guards == right.guards and left.output == right.output
    match = all(norm(a, left.domain) == norm(b, right.domain)
                for a, b in ((left.guard, right.guard), (left.output, right.output)))
    found = {}
    projections = [(left.guard, right.guard), (left.output, right.output)]

    def test(e, method):
        report["tested"] += 1
        admitted = None
        for field, (a, b) in zip(("inputs", "output"), projections):
            x = evaluate(a, e, left.domain)
            y = evaluate(b, e, right.domain)
            if field == "inputs":
                admitted = [x,y]
                for key, val in (("paper", x), ("lean", y)):
                    if val:
                        report["feasible"].setdefault(key, list(e))
            if x != y:
                # Preserve an in-domain witness even if an easier off-domain one came first.
                found.setdefault((field, x, all(admitted)), dict(
                    role=field, assignment=list(e), paper=x, lean=y, admitted=admitted, method=method))
    if budget:
        for env in samples(left, right, budget):
            test(env, "enumeration/boundary/random")
            if match and report["feasible"] and not found:
                break
    if budget and not match and not found:
        for env in itertools.islice(roots(left, right), 2048):
            test(env, "integer root probe")
            if found:
                break
    if budget and not match and not found:
        for env in itertools.islice(quadratic_forms(left, right), 1024):
            try:
                test(env, "continued fraction and linear congruence")
            except ValueError:
                continue  # Only an optional probe exceeded the arithmetic budget.
            if found:
                break
    if smt and (not match or len(report["feasible"]) < 2):
        report["smt"] = solve(left, right, timeout)
        for row in report["smt"].values():
            if "assignment" in row:
                test(row["assignment"], "SMT + replay")
    report["counterexamples"] = list(found.values())
    for label, (a, b) in zip(("inputs", "output"), projections):
        if norm(a, left.domain) != norm(b, right.domain):
            report["diagnostics"].append(label + " changed shape")
    for label in ("paper", "lean"):
        if label not in report["feasible"] and (budget or smt):
            report["concerns"][label].append("no joint witness found")
    if found:
        status = "different"
    elif match:
        status = "identical" if same else "normalized"
    else:
        status = "unresolved"
    report["status"] = status
    return report
