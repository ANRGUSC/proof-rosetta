"""Source-first intermediate readings. Only the Lean audit can accept a real reading."""
import json
import re

from .language import from_english, from_tex

REV = "a77d1fadf780d1f52fc0444b51970194776f908e"


RESEARCH_REV = "b99a6cbacc415ca1620e2212a8cc8334a71fe363"


def witness(s):
    if not re.fullmatch('[A-Za-z0-9 ()]+',s):
        raise ValueError('Unexpected character')
    tokens = re.findall(r'[()]|[A-Za-z0-9]+',s)
    stack = [[]]
    for tok in tokens:
        if tok == '(':
            stack.append([])
        elif tok == ')':
            if len(stack)==1:
                raise ValueError('Unexpected close')
            items = stack.pop()
            stack[-1].append('.group '+tree(items))
        else:
            stack[-1].append('.word '+json.dumps(tok))
    if len(stack)!=1:
        raise ValueError('Missing close')
    return tree(stack[0]),'( '+' '.join(tokens)+' )'

def tree(items):
    t='.stop'
    for a in reversed(items):
        t=f'({a} {t})'
    return t

def exact_target(text):
    ast, canonical = witness(text)
    return f'RosettaMath.Research.readExact {json.dumps(canonical)} {ast} (by rfl) (by rfl) (by rfl)'


def reading(claim, work):
    from .workflow import body
    source = body(claim)
    try:
        contract = from_tex(source) if source.startswith(("$", r"\[")) else from_english(source)
    except ValueError:
        contract = None
    if contract:
        # A sidecar must never override a complete arithmetic manuscript.
        return dict(profile="arithmetic", text=contract.english(), origin="manuscript")
    if work.get("cme_profile") not in (None, "real", "research", "arithmetic"):
        raise ValueError("Unknown CME profile")
    text = work.get("cme")
    if text is None:
        # Only recognize compact, explicitly typed real binders, never a substring.
        if not re.fullmatch(r"(?:For every|There exists) (?:real|function|set|sequence|law) [A-Za-z] \([A-Za-z0-9 ()]+\)", source):
            return None
        text = source
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Expected a nonempty Constrained Math English translation")
    try:
        canonical = from_english(text).english()
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9 ()]+", text):
            raise ValueError("Expected compact real CME or complete arithmetic sentences") from None
        if work.get("cme_profile") == "research":
            _, canonical = witness(text)
            return dict(profile="research", text=canonical,
                        origin="manuscript" if source == canonical else "translation",
                        revision=RESEARCH_REV)
        return dict(profile="real", text=text, origin="manuscript" if source == text else "translation",
                    revision=REV)
    return dict(profile="arithmetic", text=canonical, origin="translation")


def declaration(item, name, package):
    if item["profile"] == "arithmetic":
        target = from_english(item["text"]).lean()
        header = "import Std"
    else:
        research = item["profile"] == "research"
        revision = RESEARCH_REV if research else REV
        manifest = json.loads((package / "lake-manifest.json").read_text(encoding="utf-8"))
        if not any(p.get("name") == "rosettaMath" and p.get("rev") in ({revision} if research else {REV, RESEARCH_REV})
                   and p.get("url", "").removesuffix(".git") == "https://github.com/ANRGUSC/constrained-math-english"
                   for p in manifest["packages"]):
            raise ValueError("Pin rosettaMath at " + revision + " before installing real statements")
        if research:
            text = item["text"]
            if not (text.startswith("( ") and text.endswith(" )") and witness(text[2:-2])[1] == text):
                raise ValueError("Expected exact canonical research statement")
            return ("import RosettaMath.Receipt\nset_option maxRecDepth 32000\n"
                    "set_option maxHeartbeats 8000000\nnamespace RosettaSource\n"
                    f"def {name} : Prop := {exact_target(text[2:-2])}\nend RosettaSource\n")
        header = "import RosettaMath\nset_option maxRecDepth 8192\nset_option maxHeartbeats 4000000"
        # Lean must reduce check to some for this definition to elaborate.
        literal = json.dumps(item["text"])
        target = f"(RosettaMath.check (RosettaMath.normalize {literal})).get (by rfl)"
    return f"{header}\nnamespace RosettaSource\ndef {name} : Prop := {target}\nend RosettaSource\n"
