# Manuscript acquisition pilot

This development scan covers [117 fixed paper editions](manuscripts.json), one per family. It includes 90 training candidates and 27 development candidates, with no final evaluation documents. A source scan produces a list of statements to review. It confers no proof or mathematical correspondence credit.

We obtained **116 of 117 submissions**, including 115 TeX archives and one PDF. The importer found **1,802 candidate environments in 100 papers** and 964 possible prerequisite links. The [receipt](source-scan.json) records each edition, full archive SHA-256, per-paper inventory digest, field and results. The frozen manifest retains failures.

| Primary field | Selected | Sources | With anchors | Anchors | Links | Longest acyclic chain |
|---|---:|---:|---:|---:|---:|---:|
| cs.DC | 9 | 9 | 5 | 74 | 57 | 7 |
| cs.DS | 10 | 10 | 10 | 300 | 178 | 10 |
| cs.IT | 10 | 10 | 9 | 143 | 71 | 6 |
| cs.NI | 8 | 8 | 6 | 54 | 2 | 2 |
| eess.SP | 10 | 10 | 7 | 46 | 7 | 2 |
| eess.SY | 10 | 10 | 7 | 50 | 6 | 3 |
| math.AP | 10 | 10 | 10 | 227 | 156 | 8 |
| math.CA | 10 | 9 | 9 | 151 | 47 | 3 |
| math.CO | 10 | 10 | 10 | 266 | 217 | 7 |
| math.OC | 10 | 10 | 8 | 115 | 30 | 5 |
| math.PR | 10 | 10 | 10 | 217 | 137 | 6 |
| math.ST | 10 | 10 | 9 | 159 | 56 | 4 |
| Total | 117 | 116 | 100 | 1802 | 964 | 10 |

## What the scan measures

The anchors comprise 421 theorems, 849 lemmas, 321 propositions, 175 corollaries, 31 claims and 5 conjectures. 1,184 have associated proof blocks and 194 needed provisional IDs. Among retained anchors, 85 include citation commands. These may be prior work. Conjectures require separate treatment. Neither the counts nor the source heuristics establish a complete inventory of original results.

The [lexical screen](scan.py) found inequality markers in 96 papers, asymptotic or limit markers in 67, probability markers in 52 and induction markers in 24. These counts overlap. The screen searches candidate statements and adjacent proofs. It misses implicit reasoning and can mistake mentions for actual proof techniques.

Chains count nodes in the graph of LaTeX proof references. 21 papers have chains of at least five. The longest observed acyclic graph includes a 10-node chain in [2609.06022v1](https://arxiv.org/abs/2609.06022v1). One cyclic graph requires review and has no reported chain length. Kernel dependencies need independent extraction once proofs exist.

## What went wrong

The first scan yielded 1,667 candidate environments in 96 papers. Two targeted changes recovered 135 additional environments in four papers while preserving the original failure messages.

* The class declaration for [2609.14682v1](https://arxiv.org/abs/2609.14682v1) and [2609.06022v1](https://arxiv.org/abs/2609.06022v1) lived in a preamble. Selecting the unique file with `\begin{document}` via the parser's explicit-root option recovered 15 and 83 anchors respectively.
* Two manuscripts included auxiliary files with explicit extensions. The parser appended a spurious `.tex`. We resolved the exact in-archive names for [2609.05268v1](https://arxiv.org/abs/2609.05268v1) and [2609.02071v1](https://arxiv.org/abs/2609.02071v1), recovering 27 and 10 anchors. The retry accepts a single bounded regular file and rejects any claims originating in that file.

Seventeen selections remain unresolved. Eleven lacked recognized theorem environments. Six additional failures were a duplicate claim label, a reserved filename, ambiguous document roots, invalid UTF-8, a PDF-only submission and [2609.20108v2](https://arxiv.org/abs/2609.20108v2), whose exact source returned HTTP 404 on both export routes. No new version was substituted.

Raw marker counts are diagnostics only. For example, [2609.03279v1](https://arxiv.org/abs/2609.03279v1) has 60 numbered bold headings and no recognized theorem environments. The duplicate-label example [2609.18322v1](https://arxiv.org/abs/2609.18322v1) remained unresolved. The importer also correctly refused a path using a Windows reserved name. We did not silently skip the path or missing TeX input.

## Selection and replication

The [initial pilot](README.md#actual-source-pilot) contributed eleven documents. Within each of the twelve primary categories we sorted eligible abstract-screened IDs by SHA-256 of `expansion-v1:` plus the base arXiv ID, retained up to nine additional families and interleaved groups. Repeated families were excluded globally. We kept the same sample through errors, including two training records barred from learning due to [uncertain circulation dates](README.md#hypothetical-cutoff-sensitivity). This is a convenience sample for acquisition diagnostics. It should not be used to estimate field-wide rates.

Two training candidates disclosed Lean formalizations in their manuscript bodies despite passing the abstract filter. [2609.04654v1](https://arxiv.org/abs/2609.04654v1) and [2609.05847v4](https://arxiv.org/abs/2609.05847v4) are now blocked as learning sources. This is direct evidence that the metadata filter alone can miss solutions. The screen did not find any shared repository or literal statement across the two splits in the parsed documents.

The overlap screen compares literal statement fingerprints after removing labels, simple bracketed headings and spacing differences. It checks repositories cited in parsed TeX and scans for a short list of formalization terms. A missing warning does not establish freedom from leakage. Mathematical reformulations, linked or unparsed files and prior model exposure require independent review. Do not expose source archives, proof labels, unreviewed dependency hints or the resulting inventories to the solver.

From the repository root, choose an isolated private cache for permitted materials. The [arXiv programmatic export service](https://info.arxiv.org/help/bulk_data.html) is queried sequentially with a delay between requests. Omit `--fetch` for offline verification. The optional `--anchors` writes a new local file with all candidate locations and graph edges, without proof text.

```sh
python -m benchmarks.papers.scan /tmp/rosetta-src --fetch --verify --anchors /tmp/anchors.json
python -m benchmarks.papers.scan /tmp/rosetta-src --verify
```

Verification checks the entire summary and the original negative outcomes. For changed upstream archives or newly available submissions, rerun without `--verify` and record drift separately. Never overwrite the frozen assignment or count an unavailable source as a successful formalization.
