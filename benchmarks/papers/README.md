# Paper acquisition and contamination controls

**1,393 versioned research-paper records in 1,228 families.** This is a frozen sampling frame for all four [evaluation tracks](../PROTOCOL.md). It records where to obtain specific editions and what the eligibility screen found. A paper enters a formalization experiment only after source verification, independent inventory reconciliation, overlap review and claim or manuscript locking. No complete-paper success is inferred from a record, a source scan or a successful fragment.

| Split | Papers | Connected families | Use |
|---|---:|---:|---|
| Train | 905 | 777 | Eligible for learning after source, license and overlap checks |
| Development | 293 | 259 | Exposed papers, tuning, debugging and component measurement |
| Reserved evaluation | 195 | 192 | November 2026 v1 candidates, held back from generation and tuning |

The [protocol](PROTOCOL.md) and two previously solved [development projects](development.json) were committed separately. The [freeze](freeze.json) binds input editions, assignments, builder, policy, projects, controls and reserve commitments at commit [`13162c9`](https://github.com/ANRGUSC/proof-rosetta/commit/13162c920a362976b0397ccec15049638096a8ad). The SHA-256 of the freeze file is `8d7172a9799e09c86f23c765e3603ddf047a6318c5c6624a5b90ae60307b9a1e`. Keep the Git revision and digest in experiment manifests. Never regenerate this cohort to improve outcomes.

## Public workflow

Run at the repository root on Python 3.10+ using the standard library.

```sh
python -m benchmarks.papers
python -m benchmarks.papers --paper tina
python -m benchmarks.papers --split dev > /tmp/rosetta-dev.jsonl
python -m unittest benchmarks.papers.test_papers
```

The default loader checks bytes against the trusted digest on each call, including the opaque reserve commitments. It exposes only train and development rows. `tina` refers to [repository v3](https://github.com/ANRGUSC/TINA/tree/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/submissions/arxiv-v3). The [public arXiv record](https://arxiv.org/abs/2609.06351v2) stopped at v2 when sampled. No arXiv v3 was assumed. `markov` uses the [v4 manuscript](https://arxiv.org/abs/2603.07435v4) and the earlier pinned [project](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/tree/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f). Both are in the same family.

### Expanded source scan

The [117-paper acquisition experiment](SOURCE_SCAN.md) covers twelve fields and retains source hashes, draft inventory digests, citation and dependency diagnostics, importer failures and the effect of selecting an explicit TeX root. It includes the eleven development examples below. Use the [pinned selection](manuscripts.json) and [receipts](source-scan.json) to verify a private cache without shipping manuscripts or solution text.

### Actual source pilot

The sample rule takes the earliest numeric ID with `evidence=abstract` in development for each of the twelve primary categories below. Eleven categories have such a row. The `cs.DC` development rows all have prior Lean exposure and were skipped by design. We fetched eleven versioned arXiv source archives, ran Proof Rosetta's TeX reader, recorded archive and environment SHA-256 values, handled unlabeled environments with provisional per-file line IDs and extracted links from manuscript proof references. The [archive](development-inventory.json) retains **no paper text or solutions**.

| Primary field | arXiv source | Candidate environments | Reference edges | Longest candidate chain in nodes |
|---|---|---:|---:|---:|
| Probability | [2609.01007v1](https://arxiv.org/abs/2609.01007v1) | 25 | 7 | 3 |
| Combinatorics | [2609.00889v1](https://arxiv.org/abs/2609.00889v1) | 23 | 20 | 7 |
| Classical analysis | [2609.01296v1](https://arxiv.org/abs/2609.01296v1) | 14 | 6 | 3 |
| Analysis of PDEs | [2609.00735v1](https://arxiv.org/abs/2609.00735v1) | 28 | 23 | 8 |
| Algorithms | [2609.02124v1](https://arxiv.org/abs/2609.02124v1) | 43 | 29 | 4 |
| Information theory | [2609.01666v1](https://arxiv.org/abs/2609.01666v1) | 8 | 8 | 4 |
| Optimization | [2609.02038v1](https://arxiv.org/abs/2609.02038v1) | 25 | 20 | 5 |
| Systems and control | [2609.05029v1](https://arxiv.org/abs/2609.05029v1) | 0 | 0 | — |
| Wireless networks | [2609.02536v1](https://arxiv.org/abs/2609.02536v1) | 13 | 0 | 1 |
| Signal processing | [2609.03325v1](https://arxiv.org/abs/2609.03325v1) | 15 | 6 | 2 |
| Statistics | [2609.00717v1](https://arxiv.org/abs/2609.00717v1) | 23 | 0 | 1 |

Across the eleven archives the importer found 58 theorem, 107 lemma, 33 proposition, 16 corollary and 3 claim environments. Of the 217 anchors, 136 had adjacent proofs and 20 needed draft IDs. The 119 candidate edges are syntactic. They miss detached proofs and can include references to prior work. For example, the combinatorics sample cites previous results in theorem environments. Independent readers must determine which are original and which prerequisites the proof actually uses. The control paper yielded no recognized theorem environments. This failure illustrates why abstract screening alone cannot establish eligibility. Keep this paper in the denominator.

```sh
python -m benchmarks.papers.inventory /tmp/rosetta-src --sample --fetch --verify
python -m benchmarks.papers.inventory /tmp/rosetta-src --paper 2609.02536
```

The cache is outside the solver and uses filenames such as `2609.02536v1`. Omit `--fetch` for offline use. Missing downloads, changed bytes and parser drift fail the comparison. An unverified scan prints all records and exits nonzero on any error. A verified replay expects the archived negative result. Examine or adapt these anchors in a private curation area before preparing [development study cases](../study/README.md). Only release independently approved statements or permitted manuscript material to the relevant arm.

## Data collection and bias

* **1,125 arXiv candidates.** On 16 December 2026 we queried [arXiv](https://export.arxiv.org/api/query) in ascending submission order, 240 hits per category, with the inclusive UTC range 1 September through 31 October 2026. The exact returned editions are pinned in [queries.json](queries.json) so reruns need no mutable date ranking. Categories were math.PR, math.CO, math.CA, math.AP, cs.DS, cs.IT, math.OC, eess.SY, cs.DC, cs.NI, eess.SP and math.ST. Cross-listing introduces additional primary categories. We de-duplicated by arXiv base ID, required the chosen revision to predate November, and applied explicit mathematical and formal-methods regexes to metadata in [build.py](build.py). Ascending order favors early September. The method is neither a representative sample nor a guarantee of original proofs.
* **71 external Lean reports** plus **2 Proof Rosetta projects** are restricted to development. The [Moeller–Krishnamachari survey](https://github.com/ANRGUSC/lean-engineering-study/tree/114bbe59813af965e37ba2250f256b8e3714ab26/artifacts) identified 71 mathematical or algorithmic entries. Of these, 54 had public Lean repositories according to the survey. [projects.json](projects.json) preserves availability, audited editions, exact upstream commits and tree hashes where supplied. Audit scope and edition can differ from the current preprint. A reported project does not certify its proofs or their alignment. Use the separate [miniF2F, ProofNet, ProofNet-Verified and PutnamBench pins](controls.json) only as exposed controls. These four references do not inflate the paper counts.
* **195 reserved candidates** across 30 primary categories are drawn from the same survey's November 2026 eligibility sample. Of 351 mathematical candidates, 221 passed the metadata screens. We required high-confidence original deductive work, positive core claim and proof counts, v1 submission in November and no detected Lean or other formal-methods signal in specified screening fields. Known family collisions excluded 26. Of 195 remaining, 156 were classified as Lean-amenable and 39 as requiring significant library work. These are upstream model-based assessments. A later formalization, another language or an earlier related manuscript may have been missed. The partition process used bibliographic metadata, abstracts and study screening flags. No reserved paper body, solution or formalization was fetched for this experiment. Commitment resolution was preflighted before freezing. The reserved list has not been used for generation, tuning or reporting performance.
* **Families.** Merge shared normalized author names, upstream repositories, arXiv IDs and titles. Link titles with at least four distinct tokens at Jaccard similarity ≥0.60, and abstracts with at least twelve distinct four-token shingles at Jaccard ≥0.45. Take connected components. Any component with prior Lean exposure goes to development. Otherwise the first 96 bits of SHA-256 of `proof-rosetta-v1:` plus the lexicographically smallest component key select development when divisible by five. All other public records go to training. Components touching the reserve and public sets lose their reserve candidates. Name collisions can over-group and aliases can under-group. A new equivalence or collision requires explicit exclusion without replacement, even when the frozen metadata rule missed it.

## Leakage checks and limits

[study/run.py](../study/run.py) calls `validate_sources` with all paper origins for each external artifact. The separate `checked_artifact` reader also checks corpus and byte digests and an independently supplied inventory of forbidden and contributing normalized type hashes. Checkpoint, index, trained-model and history producers must report the **union** of their sources. Clearing the candidate list alone cannot remove frequency statistics, gradients or histories learned from a target.

The optional [screen.py](screen.py) adapter operates **before** constructing a paper-only semantic index. Supply exact module provenance, target and known equivalent tokenizations, blocked declaration names and an audited allowlist of library constants. It excludes unassigned modules, type matches, unresolved dependencies and all dependent users, including dependencies in declaration types. The following command builds a fresh SQLite FTS5 index and writes a descriptor for the study runner's `artifacts` list. Run it in a trusted curation area. Pass the raw output of `semantic.export`, which includes a completion sentinel. Never pass a learned index or precomputed frequencies.

```sh
python -m benchmarks.papers.screen /tmp/training.export /tmp/policy.json /tmp/clean.db > /tmp/artifact.json
```

The private policy JSON has five required data concepts. `targets` lists all development paper IDs. `origins` maps each allowed module name to all training paper IDs it draws from. `blocked_types` lists token arrays from Semantic.lean for every target and equivalent statement across the suite. Use `screen.type_digest(tokens)` on each array for the study claim's `type_hashes`. `blocked_names` and `trusted_names` are lists of exact Lean names, defaulting to empty. Rebuild for each new set of targets. The returned descriptor includes the actual type digests and index SHA-256. It excludes the private lists and all filtered theorem names. The runner rechecks the provenance and digests before staging an index. Its local pilot permits no artifacts.

These checks trust the custodian's provenance and library allowlist. The Lean prefix representation handles renamed binders but is lossy, e.g. for universe levels. It cannot detect all logical equivalences. Keep offline trials separate from curation, forbid external retrieval by a solver, and have independent reviewers check library overlap and alternative statements. Exercise the negative tests before adopting a new adapter. The public APIs cannot select a reserve target.

## Hypothetical cutoff sensitivity

Run `python -m benchmarks.papers.temporal 2026-08-31 2026-10-31 2026-11-15 2026-11-30`. These are UTC date scenarios, independent of any model provider. Counts use first arXiv submissions strictly later than each date. Two project pins lack a submission date in the public split table and are omitted here. Only the month is used for reserved records.

| Hypothetical cutoff | Train after | Dev after | Reserve after |
|---|---:|---:|---:|
| 31 August | 905 | 282 | 195 |
| 31 October | 0 | 62 | 195 |
| 15 November | 0 | 9 | 0–195 |
| 30 November | 0 | 0 | 0 |

A post-freeze metadata audit detected **16 public records** where the arXiv identifier month trails the Atom submission month. Among 12 training records in this group, seven have October, two November and three December identifiers despite September submission timestamps. The four development anomalies have October identifiers. Preserve all 16 in the inventory and set `date_mismatch`. As a conservative exclusion, `validate_sources` rejects all 12 as learning inputs. This leaves 893 date-consistent training candidates. Two further [source-level disclosures](SOURCE_SCAN.md#selection-and-replication) are excluded by family, leaving **891 candidates** pending independent review. This is a metadata discrepancy, not evidence that any particular paper leaked.

Even with an October cutoff, 62 exposed development records pass the same date test. Later publication cannot establish clean evaluation. The optional `temporal.classify` helper accepts the custodian's model revision, documented cutoff, independently reviewed first-circulation evidence and known overlap judgment. Known contamination excludes a record and missing evidence yields an uncertain status. Prospective private examples additionally require an earlier commitment and no-disclosure attestation. The custodian must authenticate all supporting evidence independently.

## Final release and replication

The commitments in `reserve.json` are SHA-256 over exact v1 edition identifiers, mapped to family IDs. They prevent accidental leakage by routine tooling. They are **not encryption**. An observer can enumerate public arXiv IDs. There is no proof of absence from model training or private author corpus. Do not make a post-cutoff claim without dated first-circulation checks and provider evidence. No private manuscripts were available here.

Only a separate custodian, after the [release conditions](PROTOCOL.md) are met, should use `final_release.py` with its explicit digest switch and pinned survey eligibility file. That utility writes a fresh file with just edition IDs, family, split and URLs. The study runner deliberately lacks a final switch. After release, `reconstruct.py` can verify a clean survey checkout at `114bbe59813af965e37ba2250f256b8e3714ab26`, refetch versioned Atom metadata into an isolated cache, reconstruct in a new directory and compare against the registered freeze digest. Consult the modules' `--help`. This network replay has not been performed after freezing. A missing edition or upstream metadata change is a replication failure to document. Never silently take a newer edition.

**Attribution.** Curated survey data © 2026 Scott Moeller and Bhaskar Krishnamachari under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) from [Lean Adoption in Engineering Research](https://arxiv.org/abs/2612.09157). We filtered, combined and regrouped survey metadata with arXiv bibliographic data and added edition commitments, source anchors and split labels. Manuscripts and third-party proofs remain with their respective rights holders.
