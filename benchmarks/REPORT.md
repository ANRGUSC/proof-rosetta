# Proof Rosetta development study

16 December 2026 · Lean 4.36.0 · Python 3.12.16 · Linux x86-64

**The strongest improvement on paper fragments came from induction.** The starting adaptive sweep verified 14 of 29 isolated goals. Bounded search with a separate decomposition pass verified 22, including every previously solved case. In three rotated trials, median warm time through independent checking fell from 19.99 s to 14.35 s. A faster first pass verified 18 in 6.42 s in another crossover. These are results on two exposed projects in one connected family. **No complete paper or previously unseen manuscript has been scored.**

[Prospective protocol](PROTOCOL.md) · [Frozen catalog](papers/) · [Source scan](papers/SOURCE_SCAN.md) · [Four tracks](study/PILOT.md) · [Generated proofs](results/comparison/) · [Worker measurements](pool.md) · [Earlier experiments](README.md)

## What the targets mean in these data

| Objective | Result | Interpretation |
|---|---|---|
| Verified generation at least 5× faster | 2.62× for the bounded sweep, 1.39× with decomposition | Both include an independent Lean check. Neither is a full manuscript run. |
| Iterative Lean interaction at least 10× faster | 2.93× for the bounded search loop | End-user interaction latency and Mathlib were not isolated. |
| 75% fewer model tokens and charges | Unmeasured | Compared deterministic arms all used zero model calls. Relative savings from zero are undefined. |
| At least twice the premise recall | 7.34× over source search and 5.27× over matched lexical | Achieved on 240 Std development queries. Transfer beyond that domain is uncertain. |
| 3× at four workers | 3.13× on 35 goals, 3.23× on 83 | Achieved on those mixed graphs. Search over the harder 29 fragments gained 1.72×. |
| 5× at eight workers | 4.80× on 83 goals, 1.67× on the harder 29 | Below target. Independent verification and uneven work remain bottlenecks. |
| Reduced aggregate memory | Unestablished | One shared process avoids duplicate starts. Measured proportional memory exceeded two LSP services in the small comparison. |
| Autonomous completion | 48.3% → 75.9% on the 29 isolated fragments | Eight gains and zero losses, a 27.6 percentage point increase. With two supplied dependency edges, one further parent closed in the integrated run. |
| Full-paper completion and mathematical faithfulness | Open | The controlled pilot scored 2/4 integrated fragments and 4/4 labeled correspondence pairs. It has no blinded human judgment. |
| No verification regressions | No relaxed acceptance rule in these runs | All ten distinct successful comparison assemblies passed fresh replay. Two optional multi-kernel integration tests remain unverified on this host. |

## Design and scope

The [registered design](https://github.com/ANRGUSC/proof-rosetta/commit/5d9d9861f8b3c7e657c6f5ccb8f602d1506347f2) precedes the [development lock](https://github.com/ANRGUSC/proof-rosetta/commit/0b236116b25c2ceb25e3990b3508229f63f5a384) and [corpus freeze](https://github.com/ANRGUSC/proof-rosetta/commit/13162c920a362976b0397ccec15049638096a8ad). The follow-up budgets, larger graphs and decomposition order were chosen after seeing development results. Repetitions test stability on fixed inputs. They give no new independent papers. The protocol requires at least ten independent families for population intervals. We give observed times and paired ranges where this condition fails.

The catalog contains **1,393 versioned paper records in 1,228 connected families**. Train, development and reserved evaluation contain 905, 293 and 195 records. Training screening excluded twelve date discrepancies and two further disclosures found in manuscript bodies. The remaining 891 still require review. The 195 November v1 candidates in 192 families have public commitments. Their manuscripts were kept out of this work. An independent custodian can recover the IDs from the pinned survey after clearance. The commitments prevent accidental access through ordinary loaders. They do not prevent deliberate enumeration or establish a provider's training cutoff. No private author cohort was supplied.

The [source experiment](papers/SOURCE_SCAN.md) obtained 116 of 117 preselected train/development editions across twelve fields. One was PDF-only. The importer found 1,802 candidate statements in 100 papers, 964 possible edges and a maximum acyclic chain of ten nodes. These require inventory reconciliation. Metadata, source receipts and syntactic links earn no completion credit. The catalog includes 71 external Lean reports, the two existing projects and separate [benchmark controls](papers/controls.json). We have not run full ProofNet, PutnamBench or a new third-party learned prover comparison.

The [29 inputs](claims/) comprise seven local steps, four abstractions and eighteen discrete adaptations from Markov and TINA. Discrete inequalities do not establish the corresponding real analysis or stochastic models. The curator could see earlier sources. A second set of propositions was written separately by the same curator and frozen for independent checks. The solver receives only the first statements during generation. [Twenty further probes](probes.py) allow public library specialization by design. Their types are derived from the test headers. They have no independent manuscript readings.

## Generation, paired timings and ablations

[Original release](https://github.com/ANRGUSC/proof-rosetta/tree/6e937d638900fbc113b2db9e2275d521ce358d8c) supplied an agent workflow without a comparable autonomous search command. A historical model run and its token ledger are unavailable. The constructed [interactive baseline](https://github.com/ANRGUSC/proof-rosetta/tree/706a99cf69746883e885e51cb51ec18950c9d4ca) tries six tactics as individual edits. The primary [starting revision](https://github.com/ANRGUSC/proof-rosetta/tree/cb65bc73406d912baced0e2b7a6737fe84a9679c) contributes both its adaptive sweep and that sweep followed by its portfolio. Stock Lean grind is the external deterministic control. No historical LLM performance is imputed.

The [first crossover](results/comparison/crossover.json) varies only the sweep in one warm server. The [second crossover](results/comparison/batched-crossover.json) adds structural refinement and the trained database. Three rounds rotate the first arm. The draft is cleared between arms. Each resulting assembly goes through a fresh process, separate expected types and transitive axiom checks. Warm total is the median of the per-run sums. Scripts were identical within each arm. Server initialization cost 0.78 and 0.84 s respectively. Shared process CPU across each nine-run crossover was 169.23 and 190.57 seconds, with maximum individual-process RSS of 891 and 913 MiB.

| Experiment and method | Verified / 29 | Search s | Fresh check s | Warm total s | Range of paired speedups vs starting sweep | Tactic bytes |
|---|---:|---:|---:|---:|---:|---:|
| A · Starting sweep | 14 | 15.76 | 1.05 | 16.83 | 1.00× | 100 |
| A · Revised sweep | 18 | 17.58 | 1.23 | 18.51 | 0.85–1.07× | 356 |
| A · Revised, 10,000 draft heartbeats | 18 | 5.38 | 1.03 | 6.42 | 2.62–2.86× | 356 |
| B · Starting sweep | 14 | 18.97 | 1.18 | 19.99 | 1.00× | 100 |
| B · Bounded sweep, then decomposition | 22 | 12.38 | 1.78 | 14.35 | 1.17–1.41× | 455 |
| B · Also query the learned index on failures | 22 | 16.12 | 1.55 | 17.63 | 1.03–1.22× | 455 |

The unbounded revision solved more yet slowed the median search. A [budget pilot](results/comparison/pilots/heartbeats.json) suggested limiting failing alternatives. The option applies only during drafting. The final scripts carry no changed options. The best budget on this sample may discard useful long tactics elsewhere. The full search remains available.

### Single-run controls

Each arm generated fresh scripts without shared history. Costs here refer to the 29-fragment arm only. The last column gives completion on the separate controls. Cold time includes opening and closing the service and the independent check, excluding package preparation and index construction. CPU includes self and reaped children. RSS is the maximum for one process, not the process-tree total. Host paging and concurrent Lean work varied widely, including an unrelated 107 s initialization in the probe study. Use the rotated comparisons above for time ratios.

| Method | Fragments / 29 | Cold s | CPU s | Peak MiB | Tactic bytes | Probes / 20 |
|---|---:|---:|---:|---:|---:|---:|
| [Interactive six tactics](results/comparison/claims-interactive.json) | 13 | 45.04 | 41.61 | 741 | 65 | [13](results/comparison/probes-interactive.json) |
| [Stock grind](results/comparison/claims-grind.json) | 13 | 64.36 | 42.95 | 659 | 65 | [11](results/comparison/probes-grind.json) |
| [Starting adaptive sweep](results/comparison/claims-adaptive.json) | 14 | 43.37 | 40.64 | 707 | 100 | [15](results/comparison/probes-adaptive.json) |
| [Starting sweep + portfolio](results/comparison/claims-portfolio.json) | 14 | 98.88 | 91.20 | 749 | 100 | [15](results/comparison/probes-portfolio.json) |
| [Revised sweep](results/comparison/claims-revised.json) | 18 | 60.97 | 41.65 | 723 | 356 | [16](results/comparison/probes-revised.json) |
| [Full refinement, no index](results/comparison/claims-structural.json) | 22 | 104.93 | 104.95 | 844 | 455 | [16](results/comparison/probes-structural.json) |
| [Full + lexical](results/comparison/claims-lexical.json) | 18 | 63.92 | 72.69 | 978 | 356 | [16](results/comparison/probes-lexical.json) |
| [Full + learned](results/comparison/claims-semantic.json) | 22 | 103.52 | 109.83 | 999 | 455 | [19](results/comparison/probes-semantic.json) |
| [Batched, no index](results/comparison/claims-batched.json) | 22 | 11.98 | 18.83 | 802 | 455 | [16](results/comparison/probes-batched.json) |
| [Batched + untrained structure and graph](results/comparison/claims-batched-semantic.json) | 22 | 16.18 | 22.83 | 912 | 455 | [19](results/comparison/probes-batched-semantic.json) |
| [Batched + learned](results/comparison/claims-batched-learned.json) | 22 | 16.33 | 23.44 | 915 | 455 | [19](results/comparison/probes-batched-learned.json) |

In the isolated runs the four new induction proofs concern orbit agreement, its converse, a drift lower bound and threshold crossing. Unindexed refinement and the learned arm produced the same 22 proofs. Lexical suggestions preceding induction did worse. Unsuccessful branching exhausted time without resolving any of the seven remaining fragments. Trying decomposition before retrieval made the index optional on this workload. On library probes the three additional successes use gcd divisibility, lcm divisibility and a grouped application of gcd lemmas. The untrained elaborated ranker matched the trained ranker on all 19. **The experiment supports a downstream benefit for structural retrieval but does not establish an incremental proof-completion benefit from fitting the model.**

The [pilot archive](results/comparison/pilots/) retains congested runs and checks rejected due to unused names in the secondary propositions. We removed redundant names in the generated type checks, locked the separately written reference versions and kept warning rejection in the independent proof checker. The [comparison verifier](check_comparison.py) reconstructed 40 runs including the two crossovers, matched the 699 repeated checked instances to ten distinct assemblies and independently re-elaborated all ten with their expected types and axiom reports. Counts include repeated measurements, never 699 distinct mathematical results.

## From prerequisites to a verified parent

On a supplied three-vertex [TINA dependency graph](results/comparison/chain.json), the system regenerated an integer factorization and a strict positivity lemma. It used both to prove the monotonicity implication, which failed in every isolated arm. A separate expression inspection confirmed both named constants in the parent's proof term. Search took 0.93 seconds. Elapsed time from service startup through fresh checking was 30.66 seconds and through dependency inspection was 62.67 seconds. This is a separate experiment with a stronger input privilege. The graph was supplied, and the two proofs were generated. It demonstrates reuse without autonomous discovery of the factorization statement.

### Integrated search with a supplied dependency graph

A [separate experiment](pool_claims.py) placed the 29 statements in a temporary package as named propositions. It supplied only the two TINA edges above. The worker pool tried positive and negative directions, decomposed unsolved goals and queried the trained index on residuals. Each run bound the generated theorem to its named proposition in a fresh process and then checked it again against the separately written reference. The source module compiled with unused-variable notices for named hypotheses in proposition definitions. The proof and reference checks rejected warnings. This performance harness uses input digests and omits the project's Gate 1 and manual review process.

The [initial pool](results/pool_claims_pilot.json) solved 19. The initial pass introduced local variables anonymously after unfolding. Tactics referring to an induction variable by name could no longer address it. Six completed observations including the prime are preserved. We stopped the remaining schedule to relieve memory and file paging pressure once a corrective experiment was running. The pilot has no complete timing comparison. Its file hashes match the driver before the [binder fix](https://github.com/ANRGUSC/proof-rosetta/commit/bab26ac2fa392141abed92e9be4a0cadecfb648d).

On retry, the worker now names explicit outer binders and retains anonymous introduction when the spelling cannot be read safely. This restored the four induction proofs. The integrated result of **23/29** includes the separately enabled monotonicity parent. The six remaining failures involve a list decomposition, positive path construction, a marginal bound, conditional orbit equivalence, a quantified threshold characterization and an innovations sum. Supplied dependency edges make this a different comparison from the 22/29 isolated run.

The [corrected run](results/pool_named.json) used a shared process with eight native threads. One fully verified warm-up preceded three rotations of one, four and eight lanes. All ten runs produced one identical assembly. Independent [proof-term inspection](results/parent-check.json) found both named prerequisites in the parent before and after the fix. Times below are medians in seconds. The last time column includes a second fresh check against the alternate readings.

| Lanes | Verified | Search | Through fresh check | Through alternate readings | Search speedup | Through both checks |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 23/29 | 21.33 | 22.30 | 23.25 | 1.00× | 1.00× |
| 4 | 23/29 | 12.41 | 13.42 | 14.59 | 1.72× | 1.59× |
| 8 | 23/29 | 12.75 | 13.78 | 14.91 | 1.67× | 1.56× |

The prime took 44.03 s through the alternate readings. The first one-lane run took 93.94 s under concurrent pressure and remains in the median. The other two took 23.25 and 20.81 s. All ten runs together used 369.93 CPU seconds in 271.71 s elapsed, peaking at approximately 1,938 MiB sampled process-tree PSS. Across the nine measured runs no service restart occurred. Increasing concurrency from four to eight provided little benefit on this uneven workload. Eight lanes slightly increased median elapsed time and summed per-request work. The larger template graphs substantially overpredict the observed speedup on the paper fragments.

## Retrieval and learning

The [index and training design](../build-proof-atlas/references/semantic.md) uses elaborated expressions, bound-variable indices, structural features and kernel proof dependencies. Live queries abstract the visible local hypotheses and goal. A sparse index supplies a shortlist. Candidate edges, type compatibility, a CPU-trained pairwise reranker and votes from analogous training goals supply ordering and groups. Lean unification and tactic execution decide applicability. The search also keeps scoped history of successes and failures. Neither retrieval nor history issues a verification receipt.

The export produced 73,902 declarations in 412 s on a contended host. The dictionary took 4.75 s and 13.38 MB before fitting. Training used 480 examples from two Std data-structure namespaces, with 1,458 observed training pairs and 8.62 s fitting time. A disjoint module sample contributed 240 exact-type-deduplicated development queries from 52 modules. Only queries with at least one eligible direct reference count. Labels represent one kernel proof's dependencies, so a useful alternative proof may earn no recall. Query latency excludes elaborating the expression.

| Method | Recall@10 | Precision@10 | Complete set@10 | nDCG@10 | MRR@20 | Median ms |
|---|---:|---:|---:|---:|---:|---:|
| Original source | 7.41% | 1.13% | 5.83% | 0.053 | 0.057 | 4.82 |
| Lexical on identical dictionary | 10.33% | 1.38% | 9.17% | 0.081 | 0.083 | 9.04 |
| Structure | 23.79% | 3.25% | 18.75% | 0.176 | 0.183 | 13.44 |
| Structure + graph | 28.14% | 4.17% | 21.25% | 0.212 | 0.228 | 10.16 |
| Random negatives | 36.85% | 5.67% | 31.67% | 0.244 | 0.232 | 9.14 |
| Hard negatives | 10.65% | 2.04% | 6.25% | 0.071 | 0.071 | 9.50 |
| Mixed negatives with prior floor | 39.28% | 5.96% | 34.17% | 0.259 | 0.241 | 9.11 |
| Mixed + analogy transfer | 54.41% | 7.88% | 49.17% | 0.407 | 0.389 | 11.44 |

The [ablation scores](results/semantic.json) give a 47.00 percentage point increase in Recall@10 over the original source arm, with a 95% paired bootstrap interval of 34.37–57.85 points. Against matched lexical the improvement was 44.08 points, interval 31.67–54.08. Both use 2,000 joint module resamples, seed 341. Module dependence, prior development inspection and possible logical equivalence across distinct types limit inference. We retain aggregate retrieval scores in Git. The [reproduction commands](../build-proof-atlas/references/semantic.md#reproduce-the-core-library-development-diagnostic) regenerate declaration-level results and trained parameters locally. The [aggregation tool](aggregate.py) checks module separation, exact query uniqueness, pairing and reconstructed means.

**Negative findings.** Hard-negative-only training lost much of the graph baseline. Mixing in random candidates and retaining prior weight floors helped. The [optional boosted model](results/semantic_boost.json) with transfer reached 53.87% Recall@10, below the simpler transfer model. Removing Std.Data and Std.Internal left 73 targets. On that post-hoc slice, transfer fell to 34.54%, below the mixed ranker's 36.67%. For dissimilar domains, measure the simpler ranker first. The standard installation needs no neural model. Dense retrieval, graph neural networks and GPU training remain research options.

## Parallelism and the verification boundary

A [shared Lean service](../build-proof-atlas/references/pool.md) imports a package once, retains isolated elaboration states for exact prerequisite closures and accepts concurrent commands. A coordinator prioritizes the critical path, feeds idle lanes and splits batches after a failed command. Resource admission considers host and cgroup limits. The runtime checks the package snapshot, discards stale pools and keeps independent LSP sessions available. This does not implement arbitrary process snapshots, distributed speculation or a hard OS memory limit.

The [scaling report](pool.md) gives cold and warm times, CPU, throughput, proportional memory, RPC overhead, restarts and the results of fixing native threads while varying request lanes. The 35-goal sweep improved 3.88× at four lanes and 3.54× at eight in one warm run with thread counts also varying. In the more controlled 83-goal trials, fixed-thread speedups were 3.23× and 4.80×. On the wider eight-thread graph, search fell from 7.40 to 1.54 s while time through the fresh parent check fell from 8.74 to 3.01 s. A service restart during an earlier heavy-import stress test motivated conservative sizing and release before independent checking. No comparable Mathlib-heavy memory study was completed.

The [integrated quorum control](results/batched_gate.json) passed the existing statement and proof gates in 25.55 s with two shared lanes. Both dependencies were found in the parent. A deliberately false universal statement was refuted against its original lock. The learned index was available but not needed. The combined branch incorporates [the concurrent correspondence work](https://github.com/ANRGUSC/proof-rosetta/commit/6275a60c8dd76678118821251cb7bbdf8692ba18), including disputed ancestor handling, controlled repairs and before/after rechecking. Search results are advisory. The dashboard and explorer expose only a [redacted, lock-matched summary](../build-proof-atlas/references/search.md). They cannot promote a draft to an audited theorem.

## Four tracks, interventions and cost

The [pilot and its scheduling amendment](study/PILOT.md) cover four familiar fragments. The runner checks input privileges and pins, stages separate generators, records resource and billing ledgers, checkpoints completed observations and keeps timeouts in the denominator. The original integrated cells used separate audits. After a timeout, new proof-only cells shared audit costs under a new prospective lock. Times across tracks cannot be compared as if all used one design.

| Track | Measured outcome | Limitation |
|---|---|---|
| Fixed statements | Starting sweep and stock grind each verified 4/4 through both gates | Saturated control |
| Translation | 4/4 controlled readings accepted by definitional equality | Inputs already contain Lean fragments |
| Correspondence | Flags alone 3/4, controlled reading with Lean 4/4 | Two negative controls, one altered endpoint and one quantifier change |
| End to end | 2/4 fragments, one two-claim timeout at 240 s | No full manuscript or independent human equivalence judgment |

The [review tooling](study/README.md) can produce blinded statement and argument packets and reconcile two readers’ decisions in future studies. A verified Lean theorem alone does not establish a paper's mathematical intent. The [separate correspondence studies](correspondence/) retain their own controls and limitations. There were zero model interactions, input and output tokens, model fees and in-run author interventions in the deterministic comparisons. Software development, source curation, independent reading preparation, failed pilot diagnosis and experiment design all required work outside the timed runs. The earlier [tool-traffic measurement](README.md#tool-traffic) counts a serialized exchange. It cannot establish billed token savings.

## Reproduction

Use a full Git checkout for the historical baselines. Run from the root with matching Lean and Lake 4.36.0 and new private output paths. Use trusted local code only. Timing comparisons use two native threads unless explicitly varied. The commands below validate retained evidence and generate new trials. Running a new trial does not replace the original observations.

```sh
export LEAN_NUM_THREADS=2 ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0
out=$(mktemp -d)
python -m benchmarks.papers
python -m unittest benchmarks.papers.test_papers
PYTHONPATH=benchmarks python -m unittest claims.test_claims
STUDY_LEAN=1 STUDY_AUDIT=1 python -m unittest discover -s benchmarks/study
python benchmarks/study/pilot_report.py
python benchmarks/check_comparison.py --lean
python benchmarks/crossover.py "$out/budget.json" --arms baseline revised 10000
python benchmarks/chain.py "$out/chain.json"
python -m unittest discover -s build-proof-atlas/tests
```

Build the two indexes following the [semantic experiment](../build-proof-atlas/references/semantic.md#reproduce-the-core-library-development-diagnostic). The following commands assume the trained file is under `run-dir` and the original source index is `source.db`. Untrained variants can be built with the [bare index command](../build-proof-atlas/references/semantic.md). The batched comparison filenames ending in `-batched-semantic` used the untrained database and those ending in `-batched-learned` used the trained one. Both call the same arm with a different index. The full arm named `semantic` used the trained database.

```sh
db=run-dir/dictionary.sqlite
for ds in claims probes
do
    for arm in interactive grind adaptive portfolio revised structural batched
    do
        python benchmarks/compare.py "$out/$ds-$arm.json" "$arm" --dataset "$ds"
    done
    python benchmarks/compare.py "$out/$ds-lexical.json" lexical --dataset "$ds" --index source.db
    python benchmarks/compare.py "$out/$ds-semantic.json" semantic --dataset "$ds" --index "$db"
    python benchmarks/compare.py "$out/$ds-batched-learned.json" batched-semantic --dataset "$ds" --index "$db"
done
python benchmarks/crossover.py "$out/batches.json" --arms baseline batched batched-semantic --index "$db"
python benchmarks/pool_claims.py "$out/dependencies.json" --index "$db"
python benchmarks/atlas_trial.py --workers 2 --batched --index "$db"
python benchmarks/check_pool_claims.py benchmarks/results/pool_claims_pilot.json benchmarks/results/pool_named.json
```

Follow the [peer review procedure](study/README.md), [worker experiments](pool.md) and [separate generation tracks](study/PILOT.md) for the rest. The development harness uses trusted processes. A genuinely blind paper study needs independent offline isolation, external overlap review and a custody decision before the final set is opened.

## Validation record

The combined live run enabled Lean, local retrieval recomputation and the Chromium layout tests. It passed 172 of 174 tests in 531.76 seconds. The two errors were the Phase 5 and Phase 6 paranoid CI integration tests. Both reached `lake check --paranoid`, where Bubblewrap reported `Failed to create NETLINK_ROUTE socket: Operation not permitted` on this host. The checker returned failure as required. No test was changed to accept a failed replay. A host permitting the required sandbox operation is needed to establish these two results. This differs from the independent fresh Lean checks on generated scripts, which completed.

The binder regression was added after that suite began. All eight refinement tests subsequently passed with Lean enabled. The final default run with optional browser and local score inputs enabled passed all 148 enabled tests with 27 live tests skipped. The separate paper catalog (16), source-mapped input (5) and study runner (13) suites passed with their live tests enabled. Test counts overlap. The browser exercise covers desktop and narrow layouts, draft visibility, stale locks and the distinction between draft and verified status.

## Next research decisions

1. Curate complete inventories from independent development families in several fields. Reconcile source boundaries, definitions, witnesses and dependencies before measuring parent coverage. Use the six remaining dependency-graph failures to test backward induction, witness construction and telescoping sums.
2. Run a matched, fixed-model study with an original-release agent, the frozen pre-change system, the combined system and at least one supported external prover. Record provider revisions, all billed inputs and outputs, fees and interventions, including failed attempts. Separate tool-call compression from model savings.
3. Evaluate retrieval on disjoint Mathlib modules and paper families, holding retrieval cost and branching budgets fixed. Compare mixed ranking against transfer under domain shift. Measure newly solved parents for each change.
4. Profile import residency and independent audit cost on dedicated hardware. Compare identical one-, four- and eight-lane workloads with whole-process memory accounting. Keep the final verifier independent even when it dominates elapsed time.
