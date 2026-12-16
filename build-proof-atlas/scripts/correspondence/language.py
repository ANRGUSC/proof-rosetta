"""Small, closed mathematical language. No user code is interpolated into certificates."""
from dataclasses import dataclass
import re

PREC = {"→": 1, "↔": 2, "∨": 3, "∧": 4, "=": 5, "≠": 5, "≤": 5, "<": 5,
        ">": 5, "≥": 5, "+": 6, "-": 6, "*": 7, "/": 7, "%": 7, "^": 9}
WORDS = {"→": "implies", "↔": "if and only if", "∨": "or", "∧": "and",
         "=": "equals", "≠": "differs from", "≤": "is at most", "<": "is less than",
         ">": "is greater than", "≥": "is at least", "+": "plus", "-": "minus",
         "*": "times", "/": "divided by", "%": "modulo", "^": "to the power",
         "¬": "not", "neg": "negative"}
SORT = {"Nat": "natural number", "Int": "integer"}
TOKEN = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*|[0-9]+|[ℕℤ∀∃,:()→↔∨∧=≠≤<>≥+*/%^¬-]")
NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
RESERVED = set("_ True False Nat Int let in by fun forall exists match then if else".split())
RESERVED.update(" ".join(WORDS.values()).split())


def render(t, names, *, english=False, domain=None):
    op, *args = t
    if op == "var":
        return names[args[0]]
    if op == "num":
        return f"({args[0]} : Int)" if domain == "Int" else str(args[0])
    if not args:
        return op
    word = WORDS[op] if english else ("-" if op == "neg" else op)
    a = render(args[0], names, english=english, domain=domain)
    if len(args) == 1:
        return f"({word} {a})"
    return f"({a} {word} {render(args[1], names, english=english, domain=None if op == '^' else domain)})"


def nodes(t):
    yield t
    for arg in t[1:]:
        if isinstance(arg, tuple):
            yield from nodes(arg)


@dataclass(frozen=True)
class Contract:
    # Variable references are slots. Original spellings are retained for readings only.
    prefix: tuple
    names: tuple
    guards: tuple
    output: tuple

    @property
    def slots(self):
        return [f"_v{i}" for i in range(len(self.names))]

    @property
    def domain(self):
        return self.prefix[0][1] if self.prefix else "Nat"

    @property
    def guard(self):
        acc = ("True",)
        for g in reversed(self.guards):
            acc = ("∧", g, acc)
        return acc

    def lean(self):
        parts = [f"{q} {x} : {d}, " for (q, d), x in zip(self.prefix, self.slots)]
        return "".join(parts) + " → ".join(render(g, self.slots, domain=self.domain) for g in (*self.guards, self.output))

    def english(self):
        parts = [f"{'For every' if q == '∀' else ('There exists an' if d == 'Int' else 'There exists a')} {SORT[d]} {x}."
                 for (q, d), x in zip(self.prefix, self.names)]
        return "\n".join(parts + [f"Assume {render(g, self.names, english=True)}." for g in self.guards]
                         + [f"Then {render(self.output, self.names, english=True)}."])

    def spec(self):
        term = lambda g: render(g, self.slots, domain=self.domain)
        row = f"(.row [{', '.join(map(term, self.guards))}] {term(self.output)})"
        for (q, d), x in reversed(list(zip(self.prefix, self.slots))):
            op = ("all" if q == "∀" else "some") + ("N" if d == "Nat" else "Z")
            row = f"(.{op} (fun {x} => {row}))"
        return row


class Parser:
    def __init__(self, text):
        if len(text) > 8192 or "--" in text or "/-" in text:
            raise ValueError("unsupported length or Lean comments")
        self.tokens = []
        for chunk in text.split():
            tokens = TOKEN.findall(chunk)
            if "".join(tokens) != chunk:
                raise ValueError(f"unrecognized token in {chunk[:40]}")
            self.tokens.extend(tokens)
        if len(self.tokens) > 256:
            raise ValueError("controlled expression too large")
        self.i = 0
        self.names = []
        self.prefix = []
        self.defs = {}

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else ""

    def take(self, token=None):
        s = self.peek()
        if not s or (token and s != token):
            raise ValueError(f"expected {token or 'term'}, found {s or 'end'}")
        self.i += 1
        return s

    def expr(self, level=1):
        op = self.take()
        if op == "(":
            t, prop = self.expr()
            if self.peek() == ":":
                self.take()
                if t[0] != "num" or not self.prefix or self.take() != self.prefix[0][1]:
                    raise ValueError("unsupported type ascription")
            self.take(")")
        elif op in ("True", "False"):
            t, prop = (op,), True
        elif op in ("¬", "-"):
            arg, prop = self.expr(5 if op == "¬" else 8)
            if prop != (op == "¬") or (op == "-" and (not self.prefix or self.prefix[0][1] != "Int")):
                raise ValueError("ill-typed unary operator")
            t = ("¬" if prop else "neg", arg)
        elif op.isdigit() and len(op) <= 24:
            t, prop = ("num", int(op)), False
        elif op in self.names:
            t, prop = ("var", self.names.index(op)), False
        elif op in self.defs:
            t, prop = self.defs[op], False
        else:
            raise ValueError("unsupported name or literal " + op)
        while PREC.get(self.peek(), 0) >= level:
            op = self.take()
            p = PREC[op]
            rhs, rhs_prop = self.expr(p + int(op not in ("→", "↔", "∨", "∧", "^")))
            if prop != rhs_prop or prop != (p < 5):
                raise ValueError("ill-typed operand or chained comparison")
            if op == "^" and (rhs[0] != "num" or rhs[1] > 128):
                raise ValueError("expected a small constant exponent")
            t, prop = (op, t, rhs), p <= 5
        return t, prop

    def parse(self):
        while self.peek() in ("∀", "∃"):
            q = self.take()
            parens = self.peek() == "("
            if parens:
                self.take()
            start = len(self.names)
            while self.peek() != ":":
                x = self.take()
                if not NAME.fullmatch(x) or x in RESERVED or x in self.names:
                    raise ValueError("invalid or shadowed binder")
                self.names.append(x)
            self.take(":")
            d = self.take()
            d = {"ℕ": "Nat", "ℤ": "Int"}.get(d, d)
            if d not in SORT or start == len(self.names) or len(self.names) > 16:
                raise ValueError("unsupported binder or domain")
            if start and self.prefix[0][1] != d:
                raise ValueError("mixed arithmetic requires explicit cast review")
            self.prefix.extend([(q, d)] * (len(self.names) - start))
            if parens:
                self.take(")")
            self.take(",")
        # Controlled source definitions are nonrecursive and expanded at use sites.
        while self.peek() == "let":
            self.take()
            x = self.take()
            if not NAME.fullmatch(x) or x in RESERVED or x in self.names or x in self.defs:
                raise ValueError("invalid definition or shadowing")
            self.take(":")
            self.take("=")
            term, prop = self.expr()
            if prop or sum(1 for _ in nodes(term)) > 128:
                raise ValueError("invalid abbreviation")
            self.defs[x] = term
            self.take("in")
        out, prop = self.expr()
        if self.peek() or not prop or sum(1 for _ in nodes(out)) > 512:
            raise ValueError("expected one complete bounded-size proposition")
        guards = []
        while out[0] == "→":
            guards.append(out[1])
            out = out[2]
        return Contract(tuple(self.prefix), tuple(self.names), tuple(guards), out)


def parse(text):
    return Parser(text).parse()


def from_english(text):
    """Consume every sentence. Ambiguous natural prose is never silently truncated."""
    parts = [s.strip() for s in text.strip().split(".")]
    if parts.pop() != "" or not parts:
        raise ValueError("expected full sentences")
    prefix, assumptions, definitions = [], [], []
    for line in parts[:-1]:
        m = re.fullmatch(r"(For every|There exists an?) (natural number|integer) ([a-zA-Z_]\w*)", line)
        if m and not assumptions and not definitions:
            q = "∀" if m[1] == "For every" else "∃"
            prefix.append(f"{q} {m[3]} : {'Nat' if m[2] == SORT['Nat'] else 'Int'}, ")
        elif line.startswith("Define ") and not assumptions and " as " in line:
            x, expr = line[7:].split(" as ", 1)
            if not NAME.fullmatch(x):
                raise ValueError("invalid defined name")
            definitions.append(f"let {x} := {math_words(expr)} in ")
        elif line.startswith("Assume "):
            assumptions.append("(" + math_words(line[7:]) + ") → ")
        else:
            raise ValueError("unrecognized sentence or scope")
    if not parts[-1].startswith("Then "):
        raise ValueError("missing conclusion")
    return parse("".join(prefix + definitions + assumptions) + math_words(parts[-1][5:]))


def math_words(text):
    for op, words in sorted(WORDS.items(), key=lambda p: -len(p[1])):
        text = re.sub(r"\b" + words + r"\b", "-" if op == "neg" else op, text)
    if any(x in text for x in ("∀", "∃", ":", ",")) or re.search(r"\b(let|in)\b", text):
        raise ValueError("unexpected binder")
    return text


def from_tex(text):
    """Second front end for a single fully quantified display, including explicit domains."""
    text = text.strip().removesuffix(".").strip()
    if text.startswith(r"\[") and text.endswith(r"\]"):
        text = text[2:-2]
    elif text.startswith("$") and text.endswith("$"):
        text = text[1:-1]
    else:
        raise ValueError("expected a single mathematical display")
    text = re.sub(r"\\(forall|exists)\s+([A-Za-z]\w*)\s*\\in\s*\\mathbb\{([NZ])\}\s*,",
                  lambda m: ("∀ " if m[1] == "forall" else "∃ ") + m[2] +
                  (" : Nat, " if m[3] == "N" else " : Int, "), text)
    repl = {"le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠",
            "land": "∧", "lor": "∨", "neg": "¬", "cdot": "*", "times": "*",
            "implies": "→", "Rightarrow": "→", "iff": "↔", "Leftrightarrow": "↔"}
    text = re.sub(r"\\([A-Za-z]+)", lambda m: repl.get(m[1], m[0]), text)
    text = re.sub(r"\^\{([0-9]+)\}", r"^\1", text)
    if "/" in text or "%" in text or "--" in text:
        raise ValueError("unresolved TeX arithmetic conventions")
    return parse(text)
