"""Encode grammar data, not tactics. The Lean side prints and interprets this data independently."""
import json
from pathlib import Path
import re

THEORY = Path(__file__).with_name("Controlled.lean").read_text(encoding="utf-8")
ARITH = {"+":"plus", "-":"minus", "*":"times", "/":"div", "%":"rem"}
CMP = {"=":"eq", "≠":"ne", "≤":"le", "≥":"ge", "<":"lt", ">":"gt"}
CONN = {"∧":"conj", "∨":"disj", "→":"impl", "↔":"iff"}


def syntax(t):
    op, *args = t
    if op in ("True", "False"):
        return f"(.truth {op.lower()})"
    if op in ("var", "num"):
        return f"(.{'index' if op == 'var' else 'lit'} {int(args[0])})"
    a = syntax(args[0])
    if op in ("neg", "¬"):
        return f"(.neg {a})"
    if op == "^":
        return f"(.power {a} {int(args[1][1])})"
    k = ("bin" if op in ARITH else "cmp" if op in CMP else "binary")
    name = (ARITH if op in ARITH else CMP if op in CMP else CONN)[op]
    return f"(.{k} .{name} {a} {syntax(args[1])})"


def encode(c):
    if not all(re.fullmatch("[a-zA-Z][0-9]*", x) for x in c.names):
        return None
    decls = [f"({str(q == '∃').lower()}, {json.dumps(x)})" for (q, _), x in zip(c.prefix, c.names)]
    inputs = ", ".join(map(syntax, c.guards))
    return (f"⟨{str(c.domain == 'Int').lower()}, [{', '.join(decls)}], "
            f"[{inputs}], {syntax(c.output)}⟩")


def theorem(c, key):
    doc = encode(c)
    if not doc:
        return None
    text = json.dumps(c.english())
    return (f"def {key}Document : Controlled.Document := {doc}",
            f"Controlled.denotes {text} {key}",
            f"⟨{key}Document, ⟨by decide, rfl⟩, rfl, rfl⟩")
