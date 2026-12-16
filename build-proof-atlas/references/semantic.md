# Premise selection from Lean expressions

Use [semantic.py](../scripts/semantic.py) after the cheap deterministic sweep stalls, especially when notations hide the applicable constants. A single SQLite file stores elaborated types, names, provenance, dependencies, postings and optional fitted weights. Only the draft search consumes suggestions. Every assembled script still needs fresh verification against the locked proposition and the normal transitive axiom and correspondence audits.

## Use in an atlas

Run these examples from the repository root with the matching Lean toolchain on PATH. Give each new build an unused output path. The first example builds a narrow, untrained dictionary for core arithmetic and lists.

```sh
python build-proof-atlas/scripts/semantic.py build core.db --bare \
  --imports Std --modules Init.Data.Nat Init.Data.Int Init.Data.List
python build-proof-atlas/scripts/auto_prove.py PROJECT --run --semantic core.db
```

For a Lake package, run the build command from the package root, use the absolute path to the script and omit `--bare`. This invokes `lake env lean`. Set `--imports` to prebuilt upstream modules and `--modules` to the narrower dotted prefixes to index. Build from trusted, pinned modules only. Imports and Lake configuration can execute code. Restrict module scope for cost as well as isolation. The compiler still loads all dependencies of the specified imports. A large environment can require increasing `--timeout` from 1,800 seconds. The default is two Lean threads.

To replicate the trained development dictionary with sparse cross-goal votes, use the following command.

```sh
python build-proof-atlas/scripts/semantic.py build learned.db --bare \
  --imports Std --modules Init.Data.Nat Init.Data.Int Init.Data.List \
  --train-modules Std.Data.DTreeMap Std.Data.DHashMap --train 480 --transfer
```

Use `--train` without `--transfer` for the lighter linear reranker on dissimilar workloads. The optional `--boost` fits an additional gradient-boosted tree model with scikit-learn. The index stores shallow JSON trees for standard-library inference. SQLite must include FTS5. Rebuild when the trusted environment, module selection, training sources, or toolchain changes. Keep data private and never commit the database, local proposal histories or unpublished goals. For repeat work an existing `.lake/rosetta/semantic.db` in the package can be picked up automatically. Explicitly select an isolated index and history for experiments.

The Python API exposes `SemanticIndex(path).find_batch(session, headers, imports, context, starts=..., limit=6)` and `find_live` for one header. Both run the actual open goal in a virtual draft. The CLI `find INDEX GOAL` and Python `find` offer a text-only fallback for callers without a Lean session. Use the live API for structural retrieval. Pass a path per worker or open a connection per thread.

## Data and trust boundaries

1. [SemanticExport.lean](../scripts/SemanticExport.lean) visits imported safe definitions and theorems under the requested module prefixes. It records the declaration's type, rendered signature, defining module, used constants of the value and direct public theorem references. Lean's `collectAxioms` filters out declarations outside the standard `propext`, `Classical.choice`, `Quot.sound` allowance. Some theorem bodies delegate to private compiler-generated helpers. Those references are recorded as dependencies but the hidden helper's proof is not flattened into a training label. Only use trusted compiled artifacts.
2. [Semantic.lean](../scripts/Semantic.lean) produces prefix trees with application arities, constants, literals, typeclass and binder kinds, and de Bruijn indices. It abstracts away binder names, source locations and resolved notation. A live goal quantifies the visible local context, excluding Lean's internal recursive auxiliary. Helper tactics and the exporter stay outside the audited proof package. The goal probe is expected to leave an unsolved example. Its diagnostic is a query only. Trees above 2,048 tokens are skipped to bound DAG expansion. Universe levels are coarsened, string literals hashed, and user definitions are not fully unfolded. The encoding cannot certify definitional equality.
3. Keep all candidate modules upstream of supervision. The build rejects overlapping module prefixes and candidate modules that import supervision transitively. `--forbid-modules` rejects a forbidden prefix anywhere in the loaded import closure, including indirect imports. The check runs after loading, so it cannot make an untrusted module safe to import. Supplying a partially solved paper or a mirror of the target still risks leakage. For a paper study, apply the [provenance and transitive exclusion screen](../../benchmarks/papers/screen.py) **before** `create` computes term or graph frequencies. Bind sources, types and file digest using [the frozen inventory checks](../../benchmarks/papers/__init__.py). Screen training rows separately. Keep the held-out family and all its versions, reformulations, descendant modules, proof files and histories outside the search workspace. A per-query exclusion list only suppresses suggestions. It cannot remove leakage from weights or corpus frequencies.
4. Only the observed dependencies within the candidate dictionary are labels. The training loader rejects coincident declaration names and removes duplicate type fingerprints. Equivalent mathematics can still have different encodings. The denominator omits targets with no in-dictionary direct labels. No proof body, proposed solution, or target theorem name enters the ranking query.

For the optional paper-only screen, keep the raw export in a private curation area and pass it directly to [screen.py](../../benchmarks/papers/screen.py). For example, run the following from a trusted Lake package with the approved module prefixes substituted and an unused output path.

```sh
PYTHONPATH=/path/to/build-proof-atlas/scripts python - <<'PYTHON'
from pathlib import Path
from tempfile import TemporaryDirectory
from semantic import export

with TemporaryDirectory(dir=".") as tmp:
    raw = Path(tmp)/"approved.jsonl"
    metadata = export(raw, ["Approved.Library"], ["Approved.Library"],
                      forbidden=["Withheld", "Solutions"])
    with Path("approved.jsonl").open("xb") as out, raw.open("rb") as src:
        from shutil import copyfileobj
        copyfileobj(src, out)
    print(metadata)
PYTHON
```

## Ranking and training

The SQLite inverted index stores fingerprints of the type, conclusion, head, constants, typed parent-child edges, subtrees and normalized lexical features. Up to 12 rare structural and five lexical terms address the first 80 BM25 candidates. Up to 36 neighbors come from direct theorem edges of the first 12 candidates. The scorer measures directional first-order pattern compatibility, shared types, binder constraints, hypothesis and conclusion overlap, operator structure, references and popularity. Lean subsequently checks actual specialization by unification. Related hits carry up to six accessible dictionary references for joint tactics and bounded reasoning context. A per-index cache retains up to 64 identical live requests. It neither caches proofs nor avoids the next goal elaboration.

The default prior works without training. The supervised option fits 17 coefficients by pairwise logistic loss over ten seeded passes. Training pairs combine each retrieved positive with up to six negatives. Mixed sampling takes one high-scoring negative and five sampled distractors, and floors coefficients at one quarter of their structural prior. This guards against learning to punish useful analogues that happen to use another proof. A missing shortlist positive contributes no pairwise gradient. With `--transfer`, all training queries can still contribute. The eight most similar operator, edge and type sets by inverse-frequency weighted Jaccard vote for their entire premise groups, adding up to 16 additional candidates. For optional boosting, 32 depth-three trees supply an additive logit residual with a positive example weight of 25.

The design adapts accessible-premise filtering and hard-negative mining from [LeanDojo and ReProver](https://arxiv.org/abs/2306.15626), hybrid lexical and graph signals from [LeanExplore](https://arxiv.org/abs/2506.11085), group coverage from [LeanSearch v2](https://arxiv.org/abs/2605.13137), and dependency traversal from [Lean Graph Search](https://arxiv.org/abs/2610.22339). [LeanHammer](https://arxiv.org/abs/2506.07477) motivates measuring actual tactic success separately. These are local CPU implementations. We did not train a neural encoder, run those external systems head-to-head or benchmark a full Mathlib environment.

## Reproduce the core-library development diagnostic

Use Lean 4.36.0 at [611c117b](https://github.com/leanprover/lean4/tree/611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9) and that revision's matching source. Use empty paths for `run-dir` and output files. The booster is optional.

```sh
python build-proof-atlas/scripts/premises.py source.db \
  LEAN/src/Init/Data/Nat LEAN/src/Init/Data/Int LEAN/src/Init/Data/List
python benchmarks/semantic_retrieval.py run-dir retrieval.json --source source.db
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python benchmarks/semantic_boost.py \
  run-dir/full.jsonl run-dir/dictionary.sqlite retrieval.json boosted.json
python benchmarks/aggregate.py retrieval.json boosted.json numerical-summary
ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 python -m unittest discover \
  -s build-proof-atlas/tests -p test_semantic.py
```

The benchmark exports Init and Std once. It puts 6,415 declarations from Init.Data.Nat, Init.Data.Int and Init.Data.List into the candidate index. Deterministic name hashes select 480 queries from Std.Data.DTreeMap and Std.Data.DHashMap for supervision and 240 from 52 other Std modules for development. The dictionary contributes no query, and a repeated exact type is excluded across these partitions. No paper enters this diagnostic. The stored [main results](../../benchmarks/results/semantic.json) and [optional booster results](../../benchmarks/results/semantic_boost.json) include aggregate scores and timings. The local commands above regenerate per-goal ranks and model parameters. The aggregation script checks disjointness and recomputes each accuracy metric before selecting the public numerical fields.

For a target with label set S, recall is the fraction of S in the top K, precision divides the hit count by K, and complete recovery requires all of S. nDCG uses binary relevance. MRR uses the first hit within 20. We average per target. The original source index has 6,586 parsed declarations. A second lexical control runs the original ranker on the same 6,415 signatures and direct theorem references used by the structural system, isolating parsing effects. Neither control has access to the query's proof.

| Development arm | Recall@1 | Recall@10 | Precision@10 | nDCG@10 | Complete@10 | MRR@20 | Median ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Source Index | .032 | .074 | .011 | .053 | .058 | .057 | 4.82 |
| Matched lexical | .046 | .103 | .014 | .081 | .092 | .083 | 9.04 |
| Structure with lexical signals | .103 | .238 | .033 | .176 | .188 | .183 | 13.44 |
| Add graph | .111 | .281 | .042 | .212 | .213 | .228 | 10.16 |
| Hard negatives only | .029 | .106 | .020 | .071 | .063 | .071 | 9.50 |
| Random shortlist negatives | .102 | .369 | .057 | .244 | .317 | .232 | 9.14 |
| Mixed with prior floor | .104 | .393 | .060 | .259 | .342 | .241 | 9.11 |
| Mixed with analogy transfer | .239 | .544 | .079 | .408 | .492 | .389 | 11.44 |
| Mixed with boosting | .129 | .398 | .060 | .276 | .338 | .265 | 101.48 |
| Boosting and transfer | .226 | .539 | .077 | .402 | .479 | .394 | 19.73 |

The transfer arm gained 47.00 percentage points of Recall@10 over source, with a paired 95% interval of 34.37–57.85 points. Against matched lexical the gain was 44.08 points with an interval of 31.67–54.08. These percentile intervals resample the 52 modules jointly across arms 2,000 times with seed 341. They measure variation across this dependent library sample. They do not estimate unseen-paper completion.

An [exploratory pilot](../../benchmarks/results/semantic_pilot.json) sampled the first 40,000 complete rows of the ongoing export against the already finished dictionary. On 100 development queries and 200 training queries, hard negatives alone reduced Recall@10 from .303 with the graph prior to .096. Several useful feature weights became negative. The redesign mixed distractors, constrained weights and tried group transfer. The expanded comparison includes previously inspected development examples. Related Std data structures remain close to supervision. Removing all Std.Data and Std.Internal queries leaves 73 targets from 23 modules. On that stricter, post-hoc slice, Recall@10 was .083 for source, .144 for matched lexical, .367 for mixed and .345 with transfer. The 26.28-point transfer gain over source has an interval of 14.00–38.16 points. **Transfer helped related goals most and slightly hurt the less related slice.** Boosting did not improve the best overall Recall@10.

The full export ran separately in 412.00 seconds wall time, 189.95 user CPU seconds and 53.18 system seconds under substantial host contention. It emitted 73,902 declarations and skipped another 47 at the axiom or size filter. Setup included a 4.75-second dictionary build (13,377,536 bytes before learning), a 1.20-second matched lexical copy and an 8.62-second mixed fit. Of 480 training goals, 270 lacked a usable pair and 56 recovered only part of their label set. The remaining and partial cases provided 1,458 pairwise comparisons. Python peak RSS was 112,336 KiB. The separate export's peak memory was not recorded. The harness measures it when launching the export itself. The optional scikit-learn 1.8.0 fit used 41,814 shortlist rows with 243 positives, 16.13 seconds and a process peak of 227,684 KiB.

Query times exclude Lean elaboration, which had already produced the input expressions. The main arms rotate per query and share a bounded expression cache. The separate boosting experiment always runs the non-transfer arm first, so it pays most cache misses. These medians are descriptive, especially under competing loads. No timing here measures verification, and the higher retrieval cost is a reason to keep the cheap sweep first. The reported run used an export made before excluding a hidden local auxiliary from **live** query probes and adding import guards. Neither affects imported declaration encoding. Reproduce with the pinned toolchain and fixed sampling algorithm. The local raw files include a dictionary digest and target fingerprints.
