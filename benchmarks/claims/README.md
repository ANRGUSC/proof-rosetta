# Development set of 29 paper-derived Lean obligations

These are **known development examples** drawn from two published formalization projects. The input lock was committed at [0b23611](https://github.com/ANRGUSC/proof-rosetta/commit/0b236116b25c2ceb25e3990b3508229f63f5a384) before comparisons on these cases. Source access during curation, possible pretraining exposure, shared mathematical content across cases and subsequent tuning rule out generalization claims. Do not treat 29 examples as 29 independent papers. Even complete success on this set would formalize neither manuscript.

[dev.json](dev.json) records each declaration's binders and conclusion, the original Lean file, its inclusive 1-based line interval, SHA-256 of those exact source bytes with their original line endings, and the mathematical scope of the adaptation. The only import is Std. The development input lock covers the entire JSON, including ordering and annotations. The runner needs only the triples returned by `claims.cases()`. Preserve the development lock and change the version for any new selection.

| Adaptation | Markov | TINA | Meaning |
|---|---:|---:|---|
| Local | 1 | 6 | A full local lemma or step in the original elementary domain, with needed local facts made explicit. |
| Abstract | 4 | 0 | The underlying logic works for arbitrary types, predicates or update functions. |
| Discrete | 9 | 9 | A related subproblem on integers or natural numbers. Arithmetic identities, comparisons and induction are preserved where stated. Real analysis and probability are outside the claim. |

### Source map

**[A Block Hierarchy for Rate-Distortion and Dispersion of Binary Markov Sources](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/blob/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f/paper/Block_Hierarchy_General_K.tex#L412-L433)**, v4. The main group comes from the full-support threshold proposition and its proof. Prefix depth zero corresponds to the paper's first moment index. The strict test on earlier prefixes and weak test on the current endpoint are distinct. The indicator and tensor cases concern the [inverse channel](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/blob/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f/paper/Block_Hierarchy_General_K.tex#L170). The word encoding supports the [converse](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/blob/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f/paper/Block_Hierarchy_General_K.tex#L590). Source paths are relative to [lean/BlockHierarchy](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/tree/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f/lean/BlockHierarchy).

**[A Theory of Information Architecture for Networked Decisions](https://github.com/ANRGUSC/TINA/tree/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/submissions/arxiv-v3)**, repository edition v3. See the [AR(1) derivation](https://github.com/ANRGUSC/TINA/blob/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/submissions/arxiv-v3/technical-appendices-v3.tex#L313-L320), [aggregate coupling](https://github.com/ANRGUSC/TINA/blob/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/submissions/arxiv-v3/main-v3.tex#L680-L687) and [balance at optimum](https://github.com/ANRGUSC/TINA/blob/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/submissions/arxiv-v3/main-v3.tex#L755-L765). The last two arguments include steps supplied by the formalizers. Cases from GaussianModels concern auxiliary nonvacuity constructions. The moment case is a pointwise implication only. The AR(1) case checks a scalar deterministic identity for arbitrary integer coefficients, with no stationarity or decay claim. Source paths are relative to [papers/arxiv-v3/lean/TinaV2](https://github.com/ANRGUSC/TINA/tree/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/papers/arxiv-v3/lean/TinaV2).

Potential lemma chains include `markov_orbit` and `markov_back` into `markov_pole`, `markov_drift` into `markov_cross`, and `tina_factor` and `tina_product` into `tina_monotone`. Each target stands alone. A result on isolated obligations must be distinguished from a run that supplies earlier verified statements.

### Checks and separation of evidence

Use Lean 4.36.0 (611c117b) and Python 3 from the repository root.

```sh
PYTHONPATH=benchmarks python -m claims.check
PYTHONPATH=benchmarks python -m unittest claims.test_claims
```

The [second readings](expected.json) were separately written by the same curator after the input freeze. They specify each target as a closed proposition. A fresh Lean process must accept reflexive equality of the two elaborated types. The negative control replaces an inclusive endpoint by a strict one. This catches encoding discrepancies but offers no independent human judgment of the translations. Neither these readings nor source checkouts belong in the solver's input.

For optional provenance verification in a separate curator workspace, use local Git repositories containing the commits linked above. The command reads the pinned Git objects even if the working trees have changed.

```sh
PYTHONPATH=benchmarks python -m claims.check --markov /path/to/markov-block-hierarchy-proof-atlas --tina /path/to/TINA
```

A separate curator exercise established solvability of all 29 types with hand-directed Lean scripts, checked each resulting theorem against its secondary type, and parsed the transitive axiom reports using `audit_lean.axiom_report`. The [curation transcript](curation-audit.txt) is a historical log, excluded from all generation scores. The curation scripts used earlier lemmas and were kept outside this repository to avoid furnishing solutions. The log alone cannot replay those proofs. Actual generation runs must produce and independently check their own scripts. No witness, parent-manuscript audit or author approval is inferred.
