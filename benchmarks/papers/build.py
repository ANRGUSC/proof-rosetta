"""Partition a metadata snapshot, without requesting any paper bodies or proof files."""
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
STUDY = "114bbe59813af965e37ba2250f256b8e3714ab26"
CATEGORIES = "math.PR math.CO math.CA math.AP cs.DS cs.IT math.OC eess.SY cs.DC cs.NI eess.SP math.ST".split()
DEDUCTIVE = re.compile(
    r"\b(prove[ds]?|proving|theorems?|conjecture|inequalit(?:y|ies)|"
    r"(?:upper|lower|tight|sharp|regret|capacity|error|approximation|convergence|minimax) bounds?|"
    r"asymptotic(?:s|ally)?|convergence (?:rate|guarantee)s?|necessary and sufficient|"
    r"optimality conditions?)\b", re.I)
FORMAL = re.compile(r"\b(lean\s*4?|coq|rocq|isabelle|agda|hol light|formaliz\w+|"
                    r"formalis\w+|machine.checked|theorem prov\w+|proof assistant\w*)\b", re.I)
REPO = re.compile(r"(?:github|gitlab)\.com/([a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+)")
FIELDS = "id split family edition published category evidence title".split()


def h(text):
    return sha256(text.encode()).hexdigest()


def tokens(s):
    s = unicodedata.normalize("NFKD", s.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in s if not unicodedata.combining(c)))


def families(rows):
    """Conservative connected components, including transitive shared metadata."""
    parent = {k: k for k in rows}
    seen = {}
    index = defaultdict(list)
    signatures = {}

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(x, y):
        a, b = sorted([root(x), root(y)])
        parent[b] = a

    for k, row in sorted(rows.items()):
        title = tokens(row["title"])
        keys = [("title", " ".join(title)), ("id", row["edition"].split("v")[0])]
        keys += [("author", " ".join(tokens(a))) for a in row["authors"]]
        keys += [("repo", r.casefold().removesuffix(".git").strip("./")) for r in row["repos"]]
        for key in keys:
            if key[1]:
                union(k, seen.setdefault(key, k))
        abstract = tokens(row["abstract"])
        shingles = set(zip(abstract, abstract[1:], abstract[2:], abstract[3:]))
        for mode, terms, minimum, threshold in (
                ("title", set(title), 4, 0.6), ("body", shingles, 12, 0.45)):
            if len(terms) < minimum:
                continue
            # Exact Jaccard threshold. Count intersections via postings.
            counts = Counter()
            for term in terms:
                postings = index[mode, term]
                counts.update(postings)
                postings.append(k)
            for other, intersection in counts.items():
                size = len(terms) + signatures[mode, other] - intersection
                if intersection >= threshold * size:
                    union(k, other)
            signatures[mode, k] = len(terms)
    return {k: root(k) for k in rows}


def read_atom(path):
    seen = {}
    for e in ElementTree.parse(path).findall("{*}entry"):
        edition = e.findtext("{*}id").split("/")[-1]
        if not re.fullmatch(r"\d{4}\.\d{5}v[1-9]\d*", edition):
            raise ValueError(f"Unexpected edition in {path}")
        title = " ".join(e.findtext("{*}title").split())
        abstract = e.findtext("{*}summary")
        comments = e.findtext("{*}comment", "")
        authors = [a.text for a in e.findall("{*}author/{*}name")]
        if not authors or not title or not abstract:
            raise ValueError("Incomplete arXiv metadata")
        seen[edition.split("v")[0]] = dict(
            edition=edition, published=e.findtext("{*}published")[:10],
            updated=e.findtext("{*}updated")[:10],
            category=e.find("{*}primary_category").attrib["term"],
            authors=authors, title=title, abstract=abstract,
            repos=REPO.findall(abstract + " " + comments),
            mentions_formal=bool(FORMAL.search(" ".join([title, abstract, comments]))))
    return seen


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def collect(atom, artifacts):
    def records(name, key):
        return {x["arxiv_id"]: x for x in json.loads((artifacts / name).read_bytes())[key]}

    eligible = records("lean_eligibility_t2.json", "sampled_records")
    panel = records("unified_15cat_panel.json", "confirmed_papers")
    audited = records("phase2_provenance.json", "records")
    flagged = set(panel)
    for f in sorted((artifacts / "slices/2026-11").glob("*classifications.json")):
        data = json.loads(f.read_bytes())
        for key in ("lean_results", "beyond_lean_results"):
            flagged.update(x["arxiv_id"] for x in data.get(key, []))
    screening = {}
    for f in sorted((artifacts / "slices/2026-11").glob("recall_calibration*.json")):
        for x in json.loads(f.read_bytes())["gh_audited_sample"]:
            screening[x["arxiv_id"]] = [r["repo"] for r in x["repos_checked"]]
            if x["has_lean_repo"]:
                flagged.add(x["arxiv_id"])
    rows, projects, queries = {}, {}, {}
    for cat in CATEGORIES:
        records_in_cat = read_atom(atom / (cat + ".xml"))
        queries[cat] = sorted(x["edition"] for x in records_in_cat.values())
        if len(records_in_cat) != 240:
            raise ValueError("Incomplete category response")
        for ident, row in records_in_cat.items():
            if (row["updated"] < "2026-11-01" and row["published"] >= "2026-09-01"
                    and not row["mentions_formal"] and DEDUCTIVE.search(row["abstract"])):
                rows[ident] = dict(row, evidence="abstract", group="early")

    confirmed = read_atom(atom / "panel0.xml")
    queries["panel0"] = sorted(x["edition"] for x in confirmed.values())
    queries["tina"] = ["2609.06351v2"]
    confirmed.update(read_atom(atom / "tina.xml"))
    for ident, item in panel.items():
        if item["role_4way"] not in ("pure_math_or_tcs", "eng_algorithmic_proof"):
            continue
        row = confirmed[ident]
        if row["edition"] != ident + "v" + str(item["version"]):
            raise ValueError("Unexpected panel edition")
        row.update(evidence="reported_lean", group="exposed")
        info = dict(availability=item["artifact_availability"])
        if item["primary_repo_host"] == "github" and "/" in item["primary_repo"]:
            row["repos"].append(item["primary_repo"])
            info["repository"] = item["primary_repo"]
        if ident in audited:
            a = audited[ident]
            info.update(audited_edition=ident + a["arxiv_version_audited"],
                        url=a["repo_url"], commit=a["commit_sha"],
                        tree_sha256=a["lean_tree_sha256"])
            for item in [a] + a["companion_repos"]:
                row["repos"].extend(REPO.findall(item["repo_url"]))
            if a["companion_repos"]:
                info["companions"] = a["companion_repos"]
        projects[ident] = info
        rows[ident] = row
    pair = json.loads((ROOT / "development.json").read_bytes())
    # arXiv currently ends at v2 for TINA. Its author metadata is used for
    # clustering only. The actual v3 manuscript is the repository pin.
    for key, item in pair.items():
        ident = item.get("arxiv", item["edition"].split("v")[0])
        rows.pop(ident, None)
        row = confirmed[ident]
        row["repos"].append(item["repository"])
        rows[key] = dict(row, group="exposed")

    candidates = {}
    for i in range(0, 351, 100):
        candidates.update(read_atom(atom / f"e2{i}.xml"))
    expected = {k for k, x in eligible.items() if x["eligibility_class"][:2] in ("L1", "L2")}
    if set(candidates) != expected:
        raise ValueError("Incomplete study metadata")
    for ident, row in candidates.items():
        x = eligible[ident]
        if (ident not in flagged and not row["mentions_formal"] and
                x["has_original_deductive_proof"] and x["confidence"] == "high" and
                x["n_core_claims"] and x["n_proof"] and row["edition"] == ident + "v1"
                and row["published"].startswith("2026-11-")):
            row["repos"].extend(screening.get(ident, []))
            rows[ident] = dict(row, group="reserve", evidence=x["eligibility_class"][:2])
    return rows, projects, queries


def partition(rows):
    roots = families(rows)
    groups = defaultdict(set)
    for k, row in rows.items():
        groups[roots[k]].add(row["group"])
    declared = {}
    embargoed = {}
    excluded = 0
    for k, row in sorted(rows.items()):
        group = groups[roots[k]]
        family = h("proof-rosetta-v1:" + roots[k])[:24]
        if row["group"] == "reserve":
            if group != {"reserve"}:
                excluded += 1
                continue
            embargoed[h(row["edition"])] = family
            continue
        if roots[k] in (roots["tina"], roots["markov"]):
            family = "rosetta-development"
        split = "dev" if "exposed" in group or int(family, 16) % 5 == 0 else "train"
        declared[k] = dict(row, id=k, split=split, family=family)
    return declared, embargoed, excluded


def build(atom, artifacts, out):
    out.mkdir(exist_ok=False, parents=True)
    rows, projects, queries = collect(atom, artifacts)
    public, holdout, rejected = partition(rows)
    write_json(out / "queries.json", queries)
    with (out / "papers.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(r for k, r in public.items() if k not in {"markov", "tina"})
    write_json(out / "projects.json", projects)
    write_json(out / "reserve.json", holdout)
    digest = lambda p: sha256(p.read_bytes()).hexdigest()
    info = dict(
        schema=1, study_commit=STUDY,
        upstream_e2_sha256=digest(artifacts / "lean_eligibility_t2.json"),
        counts=dict(Counter(r["split"] for r in public.values()), held_out=len(holdout)),
        families={k: len({r["family"] for r in public.values() if r["split"] == k})
                  for k in ("train", "dev")},
        excluded_family_collisions=rejected,
        reserve_screen=dict(Counter(r["evidence"] for r in rows.values() if h(r["edition"]) in holdout)),
        reserve_fields=dict(Counter(r["category"] for r in rows.values() if h(r["edition"]) in holdout)),
        screen=dict(Counter(r.get("evidence", "rosetta") for r in public.values())),
        sha256={f.name: digest(f) for f in [*out.iterdir(), ROOT / "PROTOCOL.md",
                                           ROOT / "development.json", ROOT / "build.py", ROOT / "controls.json"]})
    info["families"]["held_out"] = len(set(holdout.values()))
    write_json(out / "freeze.json", info)
    print(json.dumps(info, indent=2))
    print("Freeze digest", digest(out / "freeze.json"))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("atom", type=Path)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.atom, args.artifacts, args.output)
