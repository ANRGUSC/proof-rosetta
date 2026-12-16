"""Pre-search correspondence checks. These signals never constitute author approval."""
import re


def clauses(text):
    """Split unparenthesized quantifiers and implications, leaving other operators opaque."""
    remaining = text.strip()
    while remaining:
        quant = remaining[0] in "∀∃"
        delim = "," if quant else "→"
        level = 0
        for i, char in enumerate(remaining):
            if char in "([{⟨":
                level += 1
            if char in ")]}⟩":
                level -= 1
            if level == 0 and char == delim:
                lead = {"∀": "For every", "∃": "There exists"}.get(remaining[0], "Assume")
                yield lead, remaining[int(quant):i].strip()
                remaining = remaining[i+1:].strip()
                break
        else:
            yield "Show", remaining
            break


def verbalize(proposition):
    return "\n".join(f"{kind} `{value}`" for kind, value in clauses(proposition))


def parse_reading(english):
    """A deliberately small controlled language. Lean checks the recovered expression."""
    lines = english.splitlines()
    result = []
    for i, line in enumerate(lines):
        match = re.fullmatch(r"(For every|There exists|Assume|Show) `([^`]+)`", line)
        if not match or (match[1] == "Show") != (i == len(lines) - 1):
            raise ValueError("Expected binders and assumptions followed by a single Show line")
        result.append({"For every": "∀ {}, ", "There exists": "∃ {}, ",
                       "Assume": "({}) → ", "Show": "{}"}[match[1]].format(match[2]))
    if not result:
        raise ValueError("Missing statement reading")
    return "".join(result)


def risks(paper, lean, defaults=()):
    body = paper.split(r"\begin{proof}")[0]
    flags = []
    for pattern, marker, issue in (
        (r"\\exists\b|there exists?", r"∃|\bExists\b", "existence"),
        (r"\\forall\b|for (?:all|every|each)", r"∀|\bforall\b", "universal quantifier"),
        (r"\\iff\b|if and only if", r"↔|\bIff\b", "reverse implication"),
        (r"\\leq?\b|at most", r"≤|\bLE.le\b", "inclusive upper bound"),
        (r"(?<![=])<(?![=])|strictly less", r"<|\bLT.lt\b", "strict inequality"),
    ):
        if re.search(pattern, body, re.I) and not re.search(marker, lean):
            flags.append("Check " + issue)
    if re.search(r"\b(?:sufficiently|appropriate|small enough|large enough|typical|regular)\b", body, re.I):
        flags.append("Resolve qualitative assumption or threshold")
    if "∃" in lean and "∀" in lean:
        flags.append("Check witness dependence and quantifier order")
    if "→" in lean or "->" in lean:
        flags.append("Trace premises and test joint satisfiability")
    if defaults or re.search(r"/|⁻¹|\blog\b|\bsInf\b|\btsum\b|\bNat.sub\b", lean):
        flags.append("Check totalized operations and degenerate inputs")
    return flags
