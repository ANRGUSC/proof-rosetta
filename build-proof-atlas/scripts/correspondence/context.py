"""Source anchors for surrounding definitions and tacit hypotheses. Retrieval is advisory."""
from functools import lru_cache
import re

REFERENCE = re.compile(r"\\(?:ref|eqref|autoref|[cC]ref|nameref)\s*\{([^{}]+)\}")
LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")
SCOPE = re.compile(r"\b(throughout|unless otherwise|we assume|assume that|let|fix|we write|"
                   r"define|denote|for the rest|by convention|under the assumptions)\b", re.I)


@lru_cache(maxsize=12)
def index(text):
    # Cache by exact, already hash-verified contents. A context hit never supplies a new premise.
    lines = re.sub(r"(?<!\\)%[^\n]*", "", text).splitlines()
    labels, scope = {}, []
    for i,line in enumerate(lines):
        for label in LABEL.findall(line):
            labels.setdefault(label, []).append(i)
        if SCOPE.search(line) or r"\begin{definition}" in line:
            scope.append(i)
    return lines, labels, scope


def references(text):
    return [s.strip() for names in REFERENCE.findall(text) for s in names.split(",")]


def collect(root, project, claim, text):
    from atlas import read_source
    docs = {s["path"]:index(read_source(root, s).decode("utf-8-sig")) for s in project.get("tex", [])}
    anchors, unresolved, seen = [], [], set()

    def record(path, n, kind, start, end):
        excerpt = "\n".join(docs[path][0][start:end]).strip()
        anchors.append(dict(kind=kind, file=path, line=n+1, start=start+1, end=end, text=excerpt))
        return excerpt

    path = claim["file"]
    queue = references(text)
    if path in docs:
        lines, _, scope = docs[path]
        before = claim["line"]-1
        for n in [i for i in scope if i < before and
                  ("throughout" in lines[i].lower() or before-i <= 40)][-6:]:
            record(path, n, "possible convention", n, min(n+3,before))
    while queue:
        label = queue.pop(0)
        if label in seen:
            continue
        seen.add(label)
        hits = [(f,i) for f,(_,labels,_) in docs.items() for i in labels.get(label, [])]
        if len(hits) != 1:
            unresolved.append(label)
            continue
        f, i = hits[0]
        lines = docs[f][0]
        source = record(f,i,"reference "+label,max(0,i-2),min(len(lines),i+5))
        queue.extend(references(source))
    return dict(anchors=anchors, missing_or_ambiguous=unresolved, explicit=references(text))
