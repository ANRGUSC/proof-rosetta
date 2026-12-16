# Earlier Proof Rosetta search experiments

See the [new development study](REPORT.md) for paired comparisons with this starting point, negative results, larger dependency graphs and the [frozen paper catalog](papers/). The original measurements below retain their own inputs, software revisions and denominators.

These December 16, 2026 experiments measure **generation from fixed Lean statements**. They do not measure automatic translation of a whole paper or end-to-end LLM performance. The scripts generated tactic scripts without a model, submitted the assembled declarations to a fresh Lean process, checked their expected types and inspected each transitive axiom report. The atlas trial additionally ran the existing statement and proof audits. Only that trial exercises both audit gates. Historical Markov comparisons in the [project README](../README.md) remain separate.

## Within-session crossover

Lean 4.36.0 (611c117b), Python 3.12.16, Linux x86-64. These are elapsed seconds, medians of three runs per arm. The 12 and 60 instance sets share 12 templates. Five numerical draws per template test throughput and repeatability, not five independent research contributions. The first two columns of timings distinguish the search loop from the cost through an independent final check. Each warm total is the median of paired sums. All runs had zero model calls, zero model input and output tokens and zero model fees. This excludes developing the code and preparing the benchmark.

| Set | Method | Verified | Search | Fresh check | Warm total | Script bytes | Reply bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| 12 | Sequential | 9 | 2.303 | 1.005 | 3.455 | 43 | 24,180 |
| 12 | Basic sweep | 9 | 0.610 | 1.217 | 2.002 | 43 | 1,457 |
| 12 | Adaptive sweep | 12 | 0.342 | 1.285 | 2.054 | 258 | 822 |
| 60 | Sequential | 45 | 8.823 | 13.331 | 22.551 | 215 | 120,843 |
| 60 | Basic sweep | 45 | 2.240 | 4.139 | 6.344 | 215 | 7,285 |
| 60 | Adaptive sweep | 60 | 1.326 | 6.682 | 8.107 | 1,290 | 4,110 |

**Interpretation.** Sequential checks model an agent trying rfl, assumption, simp, decide, omega and grind in order on the existing persistent server, one edit per attempt. This is a constructed deterministic baseline, not a historical LLM trace. It uses the updated transport too. A basic sweep combines independent examples and cheap alternatives in one edit. The adaptive sweep adds goal-specific compositions, including monotonicity of natural powers, even powers and integer squares. These accounted for all additional solves on the transfer set. The longer scripts cost more to check. The basic sweep was fastest through verification on the initial 60-instance run but left 15 instances open.

Relative to sequential, adaptive search was 6.73× and 6.65× faster respectively. The warm totals improved by 1.68× and 2.78×. Shared server setup was 6.28 s and 10.28 s. Charging that overhead once to each arm would give 1.17× and 1.79× for a single batch. These ratios do not demonstrate a 3× whole-paper speedup. Absolute verification times were noisy on this shared machine. Sequential verification in the 60-instance crossover ranged from 4.96 to 18.95 s. The 12-instance run used 25.23 CPU seconds across all arms and the largest process RSS was 743,916 KiB. The 60-instance run used 77.39 CPU seconds and 751,516 KiB. RSS here is the high-water mark for one process, not simultaneous total memory. See [12 tasks](results/paired.json) and [60 tasks](results/scale.json).

Each crossover rotates the starting arm, clears the draft document, uses the same toolchain and fixed statements, and launches fresh Lean on all successful candidates in each arm. Search never reads any result file. Candidate proofs are regenerated on every run. The harness rejects a changed script hash between repeats within an arm. No index, training history, proof files or test answers enter the crossover. The benchmark authors knew the problem families and designed the heuristics. Fresh seeds give previously uninstantiated examples. They cannot establish generalization to unseen papers or absence of a theorem from model training data.

**Repeat after competing Lean jobs ended.** We reran the same 60 statements and all nine proof script hashes matched. Shared setup took 0.69 s. Sequential, basic and adaptive median search times were 5.33, 1.91 and 0.96 s. Their warm totals were 7.12, 3.50 and 3.21 s. This gives **5.56× faster search and 2.22× faster search through verification** with the same 45, 45 and 60 completions. Including setup once gives 2.00×. The crossover used 54.90 CPU seconds and 763,208 KiB maximum process RSS. Prefer [this run](results/repeat.json) when estimating likely speedup. The spread between runs is a reason to isolate hardware for future comparisons.

### Tool traffic

[Payload replay](results/payloads.json) repeated generation for the 12-task seed and counted serialized requests and replies separately with o200k_base. The sequential interface needed 59 requests (2,605 request tokens and 9,276 reply tokens). The adaptive interface used one request (380 and 292). The combined count fell from 11,881 to 672, or 94.3%. This is potential tool context under the specified serialization. Actual billed model-token savings remain unmeasured. Counts exclude chat framing and instruction context. The crossover's byte fields measure a different representation, the in-memory JSON reports before wrapping and wire escaping.

## Generation, ablations and audit evidence

- [Development](results/development) contains eight local subgoals extracted from two already formalized papers, five translated miniF2F statements, and five small algorithmic or algebraic checks. All seven strategies solved 17 of 18. The variable-modulus miniF2F problem 780 remained open. A pilot applying Lean's suggestion tactic to this problem emitted an incomplete proof. The independent check rejected it for an additional axiom. The current search rejects admitted or unresolved proof terms before selection, and suggestions are opt-in.
- [Generated instances](results/generated) use six count-based engineering, probability, information theory, optimization, algorithm and quorum templates with three fresh parameter draws. Sequential, fixed and ranked sweeps, the fixed tactic batch, unranked and ranked portfolios, and depth-one search each solved 12 of 18. After diagnosing the failed families the adaptive sweep reached 18 of 18 on those same inputs. Treat that improvement as development. The later crossover uses different templates. The heavy portfolio was slower than the basic sweep here. Beam search added no solves on these two small sets. One live regression requires backtracking and two further assumption steps. The inexpensive sweep is the first default.
- [Retrieval](results/retrieval.json) indexed 283,673 source candidates in 10,155 Lean files, including Init, Std, Mathlib, TINA and Markov. Building the 181,248,000-byte SQLite index took 129.43 s. The next scan took 1.25 s and reindexed zero files. Five positive controls recovered the expected declaration in the first two hits. These use known signatures, so they measure lookup only. The logged probe predates an additional penalty for forwarding aliases, so a current rerun can place the second result first. A deprecated alias initially outranked Int.sq_nonneg and the independent warning check rejected that draft. The reranker now prefers the underlying lemma.
- [Reuse](results/reuse.json) is deliberately non-blind. Learning the successful assumption tactic cut a renamed goal from two attempts to one. On integer square nonnegativity the unaided depth-one portfolio failed after 16 attempts (190 ms). Index-assisted search solved it in one (351 ms including retrieval). These are positive controls for the mechanisms, too small for a statistical claim. The cold index cost motivates lazy retrieval.
- [One worker](results/gate1.json) and [two workers](results/gate2.json) generated the same two quorum lemmas and the same parent theorem. Lean's proof closure reports both prerequisites. Each trial also checked a separately authored reading of the first statement by definitional equality. The separately audited negation of a false Boolean claim matched its original lock. No witnesses or independent human correspondence scores were collected. From package setup through the final Gate 1-bound proof and negation audits, these runs took 53.52 s and 126.42 s respectively. Generation plus independent checking took 5.50 s and 28.95 s. The two-worker run faced substantial startup and I/O contention. This tiny graph provides no evidence of a parallel speedup.
- [Markov build replay](results/rebuild-final.json) preserved the output tree hash across 120 files. Unchanged rebuilds rewrote zero files compared with 52 on [the starting revision](results/rebuild-old.json). Five-run medians went from 0.904 s to 1.075 s with [write suppression alone](results/rebuild-new.json), then to 0.239 s after caching pure definition parsing by exact text. Full input validation and status calculation still run. This replay generated no new mathematical proof.

### Provenance

| Source | Frozen input |
|---|---|
| [Markov block hierarchy](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/tree/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f) | BlockHierarchy/Converse/Tails shifted index, Four/Preliminaries weight cases, Four/WaterClasses class cases, VarianceLimit/Dyadic positivity. Local hypotheses were made explicit. Full atlas replay uses this checkout. |
| [TINA](https://github.com/ANRGUSC/TINA/tree/fb39d6f615e823e8fa8d620932bdaad3f6a18ab7/papers/arxiv-v3/lean) | NonVacuity/FiniteModels past time, two-element index, negative-one distinction and GaussianModels dyadic step. |
| [miniF2F validation](https://github.com/facebookresearch/miniF2F/blob/e4f113090ad82d64f8ce064d2f55b613a9b6bded/lean/src/valid.lean) | mathd_numbertheory 33, 132, 188, 335 and 780 translated to core Lean 4 notation. See [license](LICENSE-miniF2F). |
| [Mathlib](https://github.com/leanprover-community/mathlib4/tree/fc4f59e577feb1a4956671bc04ac18aaaf8cd842) and [Lean](https://github.com/leanprover/lean4/tree/611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9) | Source retrieval only. No Mathlib-dependent prediction is counted as checked here. |

Markov pins Lean 4.33.1. TINA uses 4.36.0 for the selected version. Neither complete paper was reproved. Only the isolated subgoals in [tasks.py](tasks.py) were ported to 4.36.0 and checked. The statements were inventoried with access to solved sources. They are explicitly development data.

## Reproduce

From the repository root with Lean and Lake 4.36.0 on PATH and the pin installed, choose new output paths. The benchmarks use Linux resource accounting. The skill itself does not depend on the benchmark harness.

```sh
python benchmarks/run.py /tmp/dev --arms sequential batch portfolio unranked one_step sweep fixed_sweep
python benchmarks/run.py /tmp/generated --seed 1319400693
python benchmarks/paired.py /tmp/transfer.json --seed 4206987978
python benchmarks/paired.py /tmp/scale.json --seed 4275303763 --blocks 5
python benchmarks/paired.py /tmp/repeat.json --seed 4275303763 --blocks 5
python benchmarks/atlas_trial.py --workers 1
python benchmarks/atlas_trial.py --workers 2
python benchmarks/retrieval.py /tmp/lemmas.db MATHLIB/Mathlib MARKOV/lean TINA/papers/arxiv-v3/lean/TinaV2 LEAN/src/Init LEAN/src/Std
python benchmarks/reuse.py /tmp/lemmas.db
python benchmarks/rebuild.py . MARKOV
python -m unittest discover -s build-proof-atlas/tests
ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 python -m unittest discover -s build-proof-atlas/tests -p test_autonomy.py
```

Use disposable source checkouts at the revisions above. To repeat the old dashboard measurement substitute a checkout of Proof Rosetta 706a99c for the first argument. The development arms include early pilot measurements. Only the paired harness is intended for comparing latency. Individual sweep times in run.py are amortized over a batch. Separate-process RSS and CPU include setup and child processes. For optional tool-token measurement use Node 24.24 and [gpt-tokenizer at 785c269](https://github.com/niieani/gpt-tokenizer/tree/785c2695acbda31ae31ef8ab6343bcd7f1dde72f).

```sh
python benchmarks/payloads.py > /tmp/payloads.jsonl
node --experimental-transform-types --import ./benchmarks/resolve-ts.mjs benchmarks/count.mjs /absolute/path/to/gpt-tokenizer/src/encoding/o200k_base.ts < /tmp/payloads.jsonl
```

## Historical proposal for the next experiment

The [prospective protocol](PROTOCOL.md) and [catalog freeze](papers/README.md) implement the first step of this proposal. Remove solved descendants and analogous versions of the same manuscript from history, retrieval and agent context. Give each arm the identical independently audited statement modules. Run fixed-model, fixed-effort trials with a real token ledger and published pricing date. Record failures and censored time through audited parents, stratifying by field and prerequisite count. Measure cold and warm runs on isolated hardware, compare worker counts under a memory budget and report paired intervals across papers. Have independent readers assess faithfulness with the proof hidden, including explicit negative controls for quantifier swaps, vacuity, endpoint changes and totalized operations.
