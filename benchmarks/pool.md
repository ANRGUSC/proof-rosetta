# Shared Lean execution study

The [worker design and operational guide](../build-proof-atlas/references/pool.md) covers normal use. These measurements separate the cost of finding a script from the cost of checking the resulting declarations in a new process.

## Workload and controls

[The scaling harness](pool_scaling.py) starts from fixed propositions in a temporary package pinned to Lean 4.36.0. It takes eight isolated Markov and TINA subgoals from the [previous development set](README.md#provenance), two parameter draws from each of twelve transfer templates, two conjunctions and a parent joining the conjunctions. Every run generates proof scripts anew. No proof files, prior outputs, model, retrieval index or history enter generation. All arms try each statement and its negation separately. They must regenerate the final parent. The fresh checker elaborates the generated declarations, checks each against its own expected proposition and rejects warnings or unexpected transitive axioms.

These are **35 development goals on one dependency graph**. The setup converts named hypotheses to explicitly quantified binders with unused names prefixed by an underscore. Source hashes pin the generated benchmark inputs. This performance harness directly builds the graph, so these hashes do not constitute Gate 1 receipts. A separate [audit trial](results/pool_gate.json) exercises the real statement and proof gates. Neither workload is evidence of unseen-paper generalization or of manuscript correspondence.

Shared and persistent LSP code was pinned by SHA-256 to `26933f9`. After three arms the run resumed from a matching immutable checkout to isolate concurrent development. The frozen prior revision is `cb65bc7`. It runs the same quick, batched generator with its original scheduling and server lifetime. Each call creates a new language server. The new shared driver uses a single Lean task service with the indicated number of lanes and the same number of native Lean threads requested with `-j`. The separate-server control uses incremental LSP sessions, one per lane. Each arm runs in a separate Python process. In the new arms the second generation retains the first run's pool. In all cases the independent checker starts afresh. Cold refers to the first service launch, without flushing the OS page cache. Preparation of the fixed input package is outside the timing window.

The [earlier 23-goal pilot](results/pool_pilot.json) used only the first transfer block and unprefixed hypothesis names. The input definitions produced linter notices for unused hypothesis names. Both generations passed independent checking. Four shared lanes spent 13.11 s cold and 1.08 s warm in search. The fresh check increased from 6.63 to 10.60 s. We renamed those unused binders in the scaling harness, expanded the graph after the pilot saturated, and retained the original pilot separately.

## Measured execution

All 12 generations returned **35/35 independently checked scripts**, each with 1,742 bytes of tactic text and the same proof digest. The table reports seconds. Totals include the new process that verifies all declarations, including the parent. The baseline's second call starts another server. All other second calls reuse their original service.

| Configuration | First search | Next search | Next fresh check | First total | Next total | Peak draft PSS (MiB) | CPU s for both calls | Mean cores |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen prior, 1 server | 6.273 | 15.426 | 8.268 | 10.014 | 23.695 | 349 | 33.75 | 1.00 |
| Persistent LSP, 2 servers | 8.880 | 2.385 | 8.396 | 14.079 | 10.782 | 511 | 40.28 | 1.61 |
| Shared, 1 lane | 12.738 | 4.845 | 8.728 | 34.196 | 13.574 | 812 | 35.26 | 0.73 |
| Shared, 2 lanes | 36.293 | 2.522 | 67.201 | 76.861 | 69.724 | 830 | 79.61 | 0.54 |
| Shared, 4 lanes | 15.819 | 1.247 | 7.589 | 35.044 | 8.837 | 796 | 32.31 | 0.73 |
| Shared, 8 lanes | 9.229 | 1.368 | 38.152 | 21.539 | 39.521 | 825 | 44.76 | 0.73 |

| Shared lanes | Warm drafts/s | Speedup over one shared lane | Parallel efficiency |
|---:|---:|---:|---:|
| 1 | 7.22 | 1.00× | 100% |
| 2 | 13.88 | 1.92× | 96% |
| 4 | 28.07 | 3.88× | 97% |
| 8 | 25.59 | 3.54× | 44% |

Four lanes cleared the 3× target in this one warm search comparison. Eight lanes fell short of 5×. Through the fresh check the four-lane improvement over one lane was 1.54× warm and disappeared on the first call. The first four-lane search spent 14.04 s in startup including 4.87 s in statement imports. The second started no new process for search and reused three nonempty context prefixes. It still spent 86% of the total in fresh verification. There is no general 5× end-to-end result.

Shared draft PSS was similar from one through eight lanes, but it exceeded the measured two-server LSP footprint. A driver that loads Lean frontend code can cost more than a simple LSP document importing only Std. Use LSP for small one-off projects and measure before increasing concurrency. We did not run four or eight independent servers because of memory pressure. The largest sampled PSS across both search and fresh checking was 1,058 MiB with eight shared lanes.

The two-lane second run incurred about 15.04 GiB of sampled reads and 47,261 major faults compared with 1.15 GiB and 4,663 faults on four lanes. These counts include fresh verification. Disk paging is a major confounder. Neither a slowdown attributable solely to two workers nor a durable speedup from adding more is established. The shared arms also vary Lean's internal thread count along with the number of active draft requests.

The [raw data](results/pool_scaling.json) include Lean and Python versions, statement and script hashes, generated source, axiom lists, per-stage latencies, starts, bytes, context reuse, retries, actual lane counts and resource measurements. Every candidate here used zero LLM calls and zero billed tokens by design. These observations cannot estimate savings against paid generation.

For each arm, CPU seconds are self plus reaped child user and system time over both runs, including service shutdown. Mean cores divide this by the corresponding wall time. The Linux sampling probe walks the process tree approximately every 75 ms plus collection time. It samples aggregate RSS and proportional set size (PSS) from `smaps_rollup`, CPU ticks, minor and major faults, read/write syscalls and storage read bytes. PSS apportions shared pages across processes. Sampled peaks can miss short spikes, process exits can hide counters and per-process PSS depends on other users of shared pages. Per-run counters are estimates. Use whole-arm CPU for resource comparisons. Instrumentation is enabled across all arms.

Only one cold and one subsequent run per configuration were collected in this crossover. Their ratio is descriptive. The runs share the same statements and are not independent samples of papers. There is no defensible population confidence interval from this experiment. The host had nine available CPUs, variable memory pressure and substantial concurrent disk paging. Timing differences between arms mix scheduler behavior with that contention. Repeat in randomized blocks on an isolated machine with Mathlib before making a scaling claim.

## Audit check under contention

The [two-lane Gate 1 and Gate 2 trial](results/pool_gate.json) used the existing [quorum fixture](atlas_trial.py). It generated both prerequisites, proved their conjunction, and found the negation of the deliberately false Boolean statement. A separate reading of the bound was checked by definitional equality. The audited parent used both prerequisites. Positive proofs used only `propext` and `Quot.sound`. The independently checked negation used only `propext` and matched the original statement lock. This trial did not collect witnesses or a human judgment.

Gate 1 took 240.05 s under severe I/O contention, generation with independent checks took 8.54 s, and Gate 2 took 34.89 s, for 283.48 s total. A single shared startup took 5.21 s of the generation stage, of which 3.86 s was importing the statement environment. The older [two-server run](results/gate2.json) was faster overall despite slower generation. This was a development trial before final scheduling telemetry was added. The report includes the `pool` field from the same trial's draft JSON on standard error. A duplicate concurrent pilot and a live test were stopped to relieve host memory pressure and are excluded from timing comparisons.

In a separate full-import stress run the warm call relaunched the server, failing the no-restart assertion. The host's out-of-memory kill count increased during the run. We could not identify the victim process. The current automatic mode defers heavy imports on small plans and releases a resident service when there is too little headroom for independent checking. These thresholds are advisory. Recheck under a dedicated memory limit before deploying a large Mathlib worker pool.

## Reproduction

From a checkout with the baseline and measured revision available, and the matching Lean/Lake pair on PATH, run on Linux. Use a new output path. Add `--resume` to continue an interrupted run from a completed arm. The script checks the retained manifest and repetition counts first. To compare changed code, omit `--revision` and use a fresh output file.

```sh
LEAN_NUM_THREADS=2 LEAN_IMPORT_WORKERS=1 python benchmarks/pool_scaling.py /tmp/pool.json \
  --blocks 2 --revision 26933f9 --repeats 2 \
  --arms shared:4 shared:1 shared:8 shared:2 baseline:1 lsp:2
python benchmarks/atlas_trial.py --workers 2
ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 python -m unittest discover -s build-proof-atlas/tests -p test_pool.py
```

### Separating batching from runtime parallelism

The additional [thread crossover](pool_threads.py) keeps a single Lean process and a fixed number of native Lean threads while varying outstanding requests. It first warms the dependency closures with an independently checked generation and then alternates the order of single and multiple lanes. It aborts if the service restarts, resource admission changes the requested configuration, any script fails or the generated assembly changes. Use it to test whether splitting a batch buys anything beyond Lean's internal command parallelism. The scaling table above varies both factors.

```sh
LEAN_NUM_THREADS=2 LEAN_IMPORT_WORKERS=1 python benchmarks/pool_threads.py /tmp/threads.json \
  --revision 6a80f02 --blocks 2 --threads 4 --pairs 2
```
