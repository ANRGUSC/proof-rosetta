"""Optional explicit transports. Never silently identify unlike witness orders."""
import re
from .language import parse, Contract


def reorder(source, candidate):
    """Only reorder the initial universal block. Keep witness dependencies fixed. Return the candidate and a closed proposition proof."""
    cut = next((i for i, (q, _) in enumerate(source.prefix) if q != "∀"), len(source.prefix))
    if (source.names == candidate.names or set(source.names) != set(candidate.names) or
        tuple(q for q,_ in source.prefix) != tuple(q for q,_ in candidate.prefix) or
        source.names[cut:] != candidate.names[cut:]):
        return candidate, None
    # Reindex the de Bruijn slots, never replace substrings in the input.
    perm = [source.names.index(n) for n in candidate.names]
    def move(t):
        if t[0] == "var":
            return ("var", perm[t[1]])
        return tuple(move(k) if isinstance(k,tuple) else k for k in t)
    moved = Contract(candidate.prefix, source.names, tuple(map(move, candidate.guards)), move(candidate.output))
    slots = " ".join(source.slots[:cut])
    to = " ".join(source.slots[perm.index(i)] for i in range(cut))
    back = " ".join(source.slots[i] for i in perm[:cut])
    proof = f"⟨fun h {slots} => h {to}, fun h {slots} => h {back}⟩"
    return moved, proof


def lift_guards(text):
    """Move a prefix guard across nonempty quantifiers. Requires a separate Lean proof."""
    prefix, guards, moves = [], [], set()
    remaining = text.strip()
    while True:
        binder = re.match(r"([∀∃])\s*([a-zA-Z]\w*)\s*:\s*(Nat|Int)\s*,\s*", remaining)
        if binder:
            if guards:
                moves.add("moveUniversal" if binder[1] == "∀" else "moveWitness")
            prefix.append(binder[0])
            remaining = remaining[binder.end():]
        elif re.search("[∃∀]", remaining) and "→" in remaining:
            g, remaining = remaining.split("→", 1)
            if g.count("(") != g.count(")"):
                raise ValueError("nested scope")
            # No use of a variable before it is bound.
            parse("".join(prefix)+g)
            guards.append(g.strip())
            remaining = remaining.strip()
        else:
            break
    if not guards:
        raise ValueError("unsupported binder shape")
    candidate = parse("".join(prefix)+" → ".join([*guards,remaining]))
    return candidate, "by simp only ["+", ".join(sorted(moves))+"]"


def adapt(source, raw):
    """Preserve the input formula. A successful transport must be replayed against it."""
    try:
        c = parse(raw)
    except ValueError:
        return lift_guards(raw)
    return reorder(source, c)
