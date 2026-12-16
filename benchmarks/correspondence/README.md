# Correspondence experiments, December 2026

**Research question.** Can a verifier detect a changed mathematical specification, even when both the source theorem and its mistranslation have proofs? The [formal contract relation](../../build-proof-atlas/scripts/correspondence/Contract.lean) compares the ordered typed quantifier prefix, joint admissible inputs and unguarded output predicate separately. A Lean proof of the relation implies equivalence of the complete propositions. Nonalignment can hold between two true propositions. See [the protocol and threat model](../../build-proof-atlas/references/semantic-checks.md) for details.

## Study design

The unit is a pair of explicit contracts except in the manuscript studies below. The comparator receives the two expressions. The reference is a supplied interpretation. No proof, mutation name, explanation, correctness label, expected witness or other row enters the prediction. Repeated constants and families are correlated. These experiments measure conforming to explicit references under the stated relation. They cannot estimate error rates for unrestricted research papers.

* [Historical](results/historical.json) covers six local, adapted Markov and TINA obligations and four miniF2F validation problems, with one mutation and an unchanged control each. See [original revisions](../README.md#provenance) and [miniF2F license](../LICENSE-miniF2F). These were known during development.
* [Mutations](results/mutations.json) varies 240 sampled integer thresholds over 13 corruptions and five controls. Each reference enters as a complete controlled English statement. The original design was informed by finite class bounds. Distinct tests include an excluded interior point, missing conjunction, added or omitted premise, misplaced implication, strictness, truncation, an impossible guard, domain and quantifier changes. The 108 separate proofs cover nine mutation families across the first 12 thresholds. They use Lean's arithmetic decision procedure. No mutant theorem can serve as a premise for equivalence checking.
* [Transfer](results/transfer.json) has disjoint source forms, coefficient ranges and seeds, including witness dependency, scaling, signed gaps, residues and zero denominators. Its designer had access to the checker. This is a generalization test within the grammar.
* [First challenge](challenge.json) came from an independent, context-isolated challenge writer. The SHA-256 commitment was `7d367b98d05cbfc0690cba105004f3f5126ff7a41527a189aac2d52022e28b75`. The comparator was [frozen before opening it](https://github.com/ANRGUSC/proof-rosetta/commit/116dd7dfb6a3cff3d79e4cc1e6c1a6fac7d2452a). Subsequent runs on these pairs are development.
* [Second challenge](prospective.json) uses 60 further original short research-style mathematical scenarios from a separate isolated writer. The file commitment was `985c90b330fb2871cbf5d6a060bae5fd5563d0cc03822eba7ead3e8ff93c7464`. The new frozen [implementation](https://github.com/ANRGUSC/proof-rosetta/commit/0081a953f7a4f104a7b1f93b1bccb60b9a7a9a09) preceded inspection. Its evaluator also checks both original Lean strings against the reconstructed contracts with `rfl`. These are new exercises inspired by research settings. They are not a private sample of published manuscripts. Model pretraining overlap cannot be excluded. The challenge writers and readers are separate contexts of the same model family.
* [Third challenge](hard-blind.json) consists of 24 new exercises from the isolated historical adversary, who saw neither of the first two challenges. The [frozen comparator](https://github.com/ANRGUSC/proof-rosetta/commit/5c00766ccc9172081440c12df6d6ae1cc33bd38f) ran in a separate checkout. One job started before the writer had finalized the file. Only the separate run matching the writer’s final SHA-256 `c18715a28669ee4f52faa5436a8cbaf3f02ef8d50438d3e4c55228ba0e6b2e12` was scored. No checker changes or label inspection intervened.
* All labels, generators and analyses are now public. Treat all these sets as development in future work. Hold out new papers by author/project, remove alternate editions, descendants and translated solutions from indexes and prompts, and freeze code and hidden labels separately before evaluation. Neither a late split of these public files nor a new random seed on the same family is a new blind study.

## Results

A flag here requires a checked counterexample to the relation or a checked prefix mismatch. A pass requires a kernel alignment proof. All other outcomes defer. A pass is not permission to mark the English paper reviewed. The deterministic policy has another, narrower flag for direct controlled matches. The tables count contract certificates. They do not count the narrower policy as a separate experiment.

| Cohort and pass | Drift flagged | Controls aligned | False passes | False flags | Deferred | Total seconds |
|---|---:|---:|---:|---:|---:|---:|
| Historical | 10/10 | 10/10 | 0 | 0 | 0 | 9.32 |
| Mutations | 3,120/3,120 | 1,200/1,200 | 0 | 0 | 0 | 824.95 |
| Transfer | 480/480 | 480/480 | 0 | 0 | 0 | 114.21 |
| [First blind](results/blind-v1.json) | 38/40 | 0/20 | 0 | 0 | 22 | 9.67 |
| [First, development 2](results/blind-v2.json) | 40/40 | 17/20 | 0 | 0 | 3 | 112.52 |
| [First, development 3](results/blind-v3.json) | 40/40 | 17/20 | 0 | 0 | 3 | 187.22 |
| [First, development 4](results/blind-v4.json) | 40/40 | 20/20 | 0 | 0 | 0 | 32.84 |
| [Second blind](results/prospective.json) | 30/30 | 17/30 | 0 | 0 | 13 | 932.89 |
| [Second, development 2](results/prospective-followup.json) | 30/30 | 19/30 | 0 | 0 | 11 | 40.95 |
| [Second, development 3](results/prospective-improved.json) | 30/30 | 29/30 | 0 | 0 | 1 | 37.42 |
| [Third blind](results/hard-blind.json) | 11/12 | 2/12 | 0 | 0 | 11 | 36.67 |
| [Third, development 2](results/hard-followup.json) | 12/12 | 12/12 | 0 | 0 | 0 | 21.73 |

**Current regression slice.** After the final arithmetic changes, [248 replays](results/regression.json) took 153.73 s on the shared host. They include 54 mutations, 30 transfer pairs, all 20 historical pairs and all 144 independently authored challenges. Lean certified 146/146 separations and 101/102 alignments. The only deferral is the unused binder in the second challenge. These rows overlap development. The 5,300 earlier historical and generated replays have their own versioned reports. The regression is a smoke test for drift between implementations.

**How the hard cases changed the checker.** The first blind run deferred an exponent of 32 and a positive Pell equation with an extra exclusion. Increasing the supported power range and interpolating univariate quadratic slices exposed the assignment `(1766319049, 226153980)` for `x² = 61 y² + 1`. A finite grid alone was insufficient. Kernel replay checked the proposed numbers. The first version also failed to accept every nontrivial control because it only tried proof when normalization already matched. Trying separate guard and output proofs recovered 17. The next iteration addressed an even product of consecutive naturals, but introduced an unused simplifier warning on a different case. We retained that run. Splitting the proof into two separately targeted obligations and supplying general lemmas about integer squares and nonzero products resolved all three deferrals. Warnings still invalidate a certificate.

On challenge two, attribution of diagnostics to individual source spans reduced expensive retries. The checker proved controls involving division by zero, truncated subtraction, sign, integer cube order, parity, squares, factorizations and modular arithmetic. Control 57 replaced a universal remainder bound with True. Both outputs hold everywhere. It passes an extensional proof when expressed with internal slots. The original-string replay still refuses the unused binder warning, and an omitted operation would also fail the stricter structural policy. No linter was disabled. Exact repairs improved from 27/30 to 30/30 after recompiling the original operation order when a changed contract had already been normalized.

The third writer hid a one-unit change in a quadratic constraint. The first run tried 1,466 assignments on row 3 with no separation. The revised search lifted continued-fraction approximants to √61 by solving a linear congruence for 5a + 6b. With a = 353263805, b = 4, d = 226153980, Lean checked that (5a + 6b)² = 61d² + 1 separates the unguarded outcomes. The assignment violates the norm guard. It cannot disprove the guarded theorem. Arithmetic rules for positive denominators, quotient intervals, signed squares, powers of two, modular scaling and integer rounding then certified all 12 controls after inspection. All 12 discrepancies could be reconstructed exactly from the reference. Some rules were developed directly from these examples. This is training performance.

Across the three frozen runs there were 79 flags on 82 drifts and 19 certificates on 62 controls, with no wrong decisions and 46 deferrals. The low untouched control coverage (30.6%) is a central limitation. Pooling here is a descriptive count, with heterogeneous checker snapshots and related cases. The separate illustrative one-sided upper bounds on false acceptance for the frozen cohorts are 7.22%, 9.50% and 22.09% under the IID assumption. The controlled case generators have much less diversity than their row counts suggest.

**Paired ablations.** On the 4,320 mutations, plain string comparison rejected all 1,200 controls, alpha-normalization rejected 960 and structural normalization alone classified all pairs correctly. Finite search without prefix checks found 2,640 of 3,120 corruptions and gave no positive certificates. Pairing the same examples against the complete verifier yields 1,680 additional correct decisions with zero losses. On the first challenge after tuning, structure alone flagged all 20 controls incorrectly, while witness search found 35 of 40 corruptions. Adding prefix and equivalence proofs yielded 25 additional correct decisions and zero losses against witness search. These are paired counts, with no assumption that template instances are independent. Runtime differences reflect cache, solver, failure isolation and machine load as well as the algorithm. Comparing these totals as a speedup would be misleading.

**Repairs.** For the 3,120 and 480 engineered discrepancies the repair loop recovered exactly the supplied reference expression in every case with no spurious control repairs. This measures reconstruction from a trusted contract. It gives no estimate of recovery from ambiguous prose. The candidate is revised by scope, input and output, reparsed and rechecked. The reference is already available, so exact recompilation is a simple competing method for this task. A recovered expression is not a regenerated proof. The separate integration trial exercises project invalidation and reproving.

**Uncertainty.** Recall is flagged drift divided by all drift. Precision is drift among flags. False acceptance and false rejection divide false passes and false flags by all drift and controls respectively. Deferrals stay in the denominators for recall and control coverage. Pair coverage counts a pass or flag. Each result file gives the full confusion counts, paired differences, detection and repair time, median and p95 latency, and a one-sided 95% exact binomial upper limit under a hypothetical IID sampling model. With zero errors in n independent draws, that upper limit is 1 − 0.05^(1/n). The constructed threshold data violate the independence assumption. For illustration, even 0/40 gives 7.22% under IID. A small bound obtained by pooling thousands of siblings would not be defensible for papers. There is no probability predictor, so no calibration curve, ECE or fabricated confidence score. Model calls, inference tokens and model fees for deterministic scoring are zero. Model usage for authoring challenges, agent-assisted implementation and blind reading was not metered. Total dollars and model latency for those activities are unknown.

### Leakage audit

A [separate reconstruction](results/holdout.json) verifies each challenge commitment and the frozen aggregate scores against its row decisions and replay coverage. It compares both sides of every later pair against both sides of all earlier cohorts after alpha-renaming, arithmetic normalization and logical normalization. The second writer independently produced three previously exposed reference formulas. The zero-based matches were second 1 to first 23, second 39 to first 5, and second 53 to first 27. All three had been correctly classified. The third cohort had no such collisions. Independent generation and blinded access alone did not ensure disjointness.

After those three exclusions the frozen runs identified **78/81 discrepancies (96.3% recall)**, with 78/78 correct flags, zero false passes, zero false flags, and 17/60 certified controls. The 46 deferrals include three drifts. Overall coverage is 95/141 (67.4%). This stricter analysis was added after inspection. It is descriptive and does not replace the original raw results. The held-out pool is small, includes three versions of the detector, and may share structures, topics and training exposure even after exact normalized collisions are removed. Its zero observed false passes cannot establish a paper-level error bound.

For the next study, have the independent data curator run `python benchmarks/correspondence/holdout.py --screen hidden.json` in isolation. Require exit status zero before sealing. The command reports hashes and row indices, and rejects cross-cohort collisions and repetitions within that input without printing formulas or labels. The curator must also segregate related papers and definitions by provenance. Keep the checker, prediction file and labels at distinct committed digests. Unseal only after the predictions are immutable. The current benchmark runner is reproducible, but it is not a secure evaluation server.

## English-only trials

A fourth isolated role received only the 60 English sentences from challenge two, with the same arithmetic grammar as the reference writer. The [translations](independent.json) were committed by SHA-256 `7e0546eb8fdab09b012f7ef71ad017ad1c01ba11aeabf63a23f4eb84cdf9c555` before comparison. The [positional reading](results/source-trial.json) found 48 agreements, seven separations and five unresolved. [Explicit transports](results/source-transport.json) raised this to 54 agreements and six separations. Lean also checked both original formulas and every transport. Permuting independent universals can change positional comparisons. Moving a guard past an existential requires a nonempty domain and absence of capture. The remaining differences are informative.

| Zero-based row | What changed |
|---:|---|
| 1 | Fitting the new burst is a test in one reading and an obligation in the other. A burst of one with zero backlog and zero capacity separates the inputs. |
| 12 | Strictly ordered clock frames and unequal frames disagree at timestamps (0, −1), outside the stipulated order. |
| 18 | A characterization of bin membership and a one-way consequence of the assignment have different guards. |
| 21 | A positive modulus was implicit for one translator. Lean computes a remainder even at zero. |
| 24 | An explicit bound and an existentially quantified bound have different witness structure. |
| 38 | For congruence to 1 modulo k, the reference uses x % k = 1. The reader uses x % k = 1 % k. At k = 1 the second admits every x, as mathematical congruence requires. Blindly repairing to the reference would lose that case. |

The different results concern interpretation. Agreement with the reference writer is not an accuracy estimate. The independent trial used only one reader per statement. No claim has been made that the original authors would endorse these choices.

A second source-only reader, previously exposed only to the unrelated Markov manuscript, saw the 24 English statements from the third challenge. Its [output](third-independent.json) had SHA-256 `90b2f8f9d21a73fff1b829da1d1c101a2fd50e65751f7893b827e19fe69f3dcd`. [Initial replay](results/third-source.json) gave 18 strong agreements and six separations. Permutations of the initial universal block, keeping existential witnesses in place, recovered rows 11 and 22. The [first auxiliary pass](results/third-domain-first.json) proved the symmetric-difference formulas agree on their input domain. The [extended pass](results/third-domain.json) proved two more equivalences on the domain.

| Row | Strict comparison | Supplemental theorem or witness |
|---:|---|---|
| 1 | Subtracting one on naturals and comparing strictly differ at zero. | Positive divisibility and the bounds on the partial counts rule out zero groups on the admissible inputs. |
| 5 | The domains are nonnegative integers and naturals. | Lean proved the nonnegative embedding preserves guards and outcomes. |
| 10 | Two formulas for the size of a symmetric difference differ outside the set-size bounds. | Both input predicates agree and both formulas give the same test under those bounds. |
| 13 | One reading allows signed perturbations. | For x = 1, y = 0, c = −1 and k = 2, the signed guard holds and the natural embedding excludes c. The text specifies nonnegative errors and leaves the sign of the perturbation open. |

Thus 20/24 passed the stronger reading and three more have a separate admissible-domain bridge. Preserve all four strict separations. No result was relabeled to increase the primary score. Applying the [same auxiliary test](results/second-domain.json) to the prior 60 readings certified the distinction between strictly ordered and unequal frames on the admitted domain. These post-inspection diagnostics do not measure error on fresh translations.

## End-to-end repair

The [first run](results/end-to-end.json), [text-witness run](results/end-to-end-text.json) and [automated replanning run](results/end-to-end-automatic.json) exercise a real Lake package rather than a simulated pass. A provable base declaration excludes n = 3. Scheduling blocks it and its child. The repair transaction archives the old statement, rewrites the declaration, recomputes both locks, and restores both to draft status. Fresh proof search discharges the two claims in dependency order. A separate final audit checks the declarations, axioms, hashes and correspondence. The automatic run took 236.76 s. The later runs include an exact English grammar derivation for the base and a canonical reading of the TeX child. None used model calls. The project-level optional named hypothesis witness remains absent. The contract certificate separately checks concrete input assignments. The integration test covers a two-claim package, not large heterogeneous dependent developments.

## Full-paper audit

[Markov data](results/markov.json) binds the ten historical statement receipts and the exact TeX at [43e9c0b](https://github.com/ANRGUSC/markov-block-hierarchy-proof-atlas/tree/43e9c0b1556e4fee4560b6154cd3cd470ec18f9f). The [paper-only](paper-reading.json) and [Lean-only](lean-reading.json) readers filled eight fields per result without exchanging conclusions. An [independent adversary](adversary.json) identified 37 leads in the 80 paired fields. These are hypotheses for investigation. They do not mean 37 errors. No full Markov claim received an arithmetic alignment certificate. The historical receipts predate the current Statements isolation and witness checks. We replayed the receipt bindings and rendered the atlas without reproving the whole paper.

**One consequential ambiguity.** Proposition 5 says “while” the prefix maximum stays below z. The Lean proposition requires every preceding maximum through the current step to be below z. That follows the argument's stopping convention. A pointwise reading which restarts when the maximum later falls below z fails. Take p = 7/15, D = 2/5, ρ = 1/15, z = 1/5. At step 2 the maximum is 1/3. At step 5 it is 244/1425, below z again. A restart predicts 6881/3075 for step 6, while the true maximum is 2599/825. [Direct enumeration](markov.py) sums rational probabilities over paths. Separately [Restart.lean](Restart.lean) enumerates signed prefix states retaining nonpositive intermediate masses. Lean proved the finite calculation without axioms. Connecting that independent finite model to the paper's Real-valued definitions remains a modeling step. This finding supports making the cumulative guard explicit. It does not refute the locked Lean theorem.

A second lead concerned variance at the biased zero-rate endpoint. The manuscript already distinguishes the backward slope from zero slope near line 179. Reading the theorem without that context can mislead a reviewer.

## Related work and design choices

The [Lean IR tool](https://github.com/pengzhang91/lean-ir-tool/tree/5380170bd9cc4a1717295a3d8a529c0325c0c424) motivates saved readings and kernel reconstruction. [Naproche](https://naproche-net.github.io/) illustrates the value and limits of a controlled language. [Proof Finder](https://github.com/NousResearch/proof-finder/tree/05d96d33b045a668c5a8644f8f550a940fb91f57) motivates dual-polarity search. [Formal Papers](https://github.com/google-deepmind/formal-papers) highlights definitions, shared libraries and transitive axiom dependencies. [BEq+](https://aclanthology.org/2025.emnlp-main.907/), [structure-aware equivalence](https://arxiv.org/abs/2610.25018), [the faithfulness gap](https://arxiv.org/abs/2606.16541), [round-trip repair](https://arxiv.org/abs/2604.25031) and [synthetic evaluation](https://arxiv.org/abs/2612.08350) motivated separating structural proof from semantic judgment and studying acceptance on hard controls. The benchmarks, relation and implementations differ. No head-to-head superiority claim follows.

## Reproduction

Use Python 3.12, Lean and Lake 4.36.0 (611c117b), and optionally z3-solver (5.5.0.0 in this environment). Run from the repository root, with the installed Lean on PATH and fresh output paths. The standalone evaluator never reads prior reports. The large development and transfer batches were run using the first frozen implementation. The prospective study used the second. Later versions have different source hashes, proof programs and failure handling. Replay at a historical commit with the corresponding input JSON from this directory for byte-level comparison of generated proof digests.

```sh
python benchmarks/correspondence/holdout.py
python benchmarks/correspondence/regression.py /tmp/regression.json
python benchmarks/correspondence/evaluate.py historical /tmp/historical.json --lean --smt
python benchmarks/correspondence/evaluate.py mutations /tmp/mutations.json --lean
python benchmarks/correspondence/evaluate.py transfer /tmp/transfer.json --lean
python benchmarks/correspondence/evaluate.py blind /tmp/first.json --lean --smt
python benchmarks/correspondence/evaluate.py prospective /tmp/second.json --lean --smt
python benchmarks/correspondence/evaluate.py hard /tmp/third.json --lean --smt
python benchmarks/correspondence/source_trial.py
python benchmarks/correspondence/source_trial.py --transport
python benchmarks/correspondence/source_trial.py --transport --hard
python benchmarks/correspondence/end_to_end.py
python benchmarks/correspondence/markov.py /path/to/markov
lean benchmarks/correspondence/Restart.lean
python -m unittest discover -s build-proof-atlas/tests
ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 python -m unittest discover -s build-proof-atlas/tests -p test_correspondence.py
```

The initial evaluator read source hash metadata at completion. Files edited during a long job could therefore have newer on-disk hashes than the running code. Use the frozen code revisions and actual certificate digests for provenance. The third evaluator snapshots the files at startup. The initial results predate additional checks of input membership, canonical English and agreement restricted to admissible assignments. Do not infer that all historical results contain those newer checks.

The quick regression script replays at least three parameter values from every mutation and transfer family, plus all historical and independently authored challenge pairs. Set distinct output names. To reproduce a blind snapshot, use the input files from the present directory with the linked historical code in a separate checkout. Do not treat a rerun on now-public data as blind.

The agent readings are fixed research artifacts. Re-run the deterministic comparisons on those exact bytes. New model generations form a different trial. Hardware, concurrent Lean jobs and cold filesystem caches materially affect wall time. Timing is descriptive.

## Replay outside the generating process

Run `python benchmarks/correspondence/checker_trial.py` with Lean 4.36.0. The generated test module combines a missing boundary, a natural-to-integer bridge, the large Pell witness and an existential equivalence, with controlled English derivations. The module SHA-256 was `e86d824195fd62265578b15224701d9ee078d93da81393fbec65612a7c2b0d9a`. The built-in `leanchecker --fresh Evidence` succeeded in a new process. This is a fresh replay using Lean's kernel.

On a compatible Linux host, append `--paranoid` to check the five specified theorem roots and their transitive dependencies with Lake's additional checkers. The [Lake manual](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/) distinguishes default package targets from an explicit export. We use the [exporter's declaration list](https://github.com/leanprover/lean4export/blob/master/Main.lean), verify every requested root has a theorem body and check the export SHA-256 before and after the external command. This binds the result to the supplied export, subject to trust in the exporter and project build. Continue to run ordinary source, lock, challenge/solution and axiom audits independently.

The live export was 23,456,440 bytes with SHA-256 `b7e6481f3e24a69cf12437f868b054281f025e72a8f30ba6e14220ba1eeb379f`. The external-kernel run was **unverified**. Bubblewrap could not create the required network namespace socket in this workspace. The production verifier returned an error without issuing a successful receipt. No sandbox setting was weakened. The two existing integration fixtures originally passed unsupported positional targets to Lake when run with 4.36.0. We corrected the invocation and reran the test fixtures with the existing Comparator and lean4checker doubles and an explicit external Lake test double. The real build, export and root checks run in these fixtures. They exercise the integration contract only. The test-only environment switch `PROOF_ATLAS_TEST_STUB_EXTERNAL_LAKE=1` has no effect on the verifier or on the standalone trial.
