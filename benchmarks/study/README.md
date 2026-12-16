# Development study runner

The [prospective protocol](../PROTOCOL.md) defines what a scientific result would mean. This runner is for **development**. It rejects unknown, training and held-out targets. It exercises generation, isolation, scoring and failure handling on self-contained Lean 4 propositions over Std. It does not infer that a manuscript has a complete inventory, that pretraining was clean or that mathematical prose matches a proposition.

See the [four-track pilot](PILOT.md) for the actual inputs, observations, timeout and scheduling amendment.

## Reproduce

Use Linux with Git, Python 3.10+, and matching standalone Lean and Lake 4.36.0 on PATH. Run from a Git checkout containing the baseline objects. Put outputs in a private directory outside the checkout. The lock and manifest contain the private references and labels.

```sh
python benchmarks/study/run.py freeze benchmarks/study/pilot.json /tmp/pilot.lock
python benchmarks/study/run.py run /tmp/pilot.lock /tmp/pilot-out
python benchmarks/study/run.py summarize /tmp/pilot-out
python -m unittest discover -s benchmarks/study
STUDY_LEAN=1 python -m unittest discover -s benchmarks/study
```

`freeze` canonicalizes the input, validates the corpus and all track/arm combinations, resolves commits to full IDs, hashes the study engine, records the Python and Lean/Lake versions and pins any declared adapter source and artifact bytes. Commit the lock or publish its digest to the custodian **before** running. SHA-256 envelopes detect accidental edits. They do not authenticate the study author. The runner extracts only Python and Lean files at the top level of the pinned scripts directory and in its correspondence package via Git. The historical verifier is fixed across arms. To test new code, add a copy of an arm with a different ID and `commit` set to the tested commit or `HEAD`. Commit local changes first. A `basic` arm disables enhanced sweep routes. Freeze to a fresh file and run into a new directory. The original manual workflow requires a real agent run. It cannot be represented by marking every unscheduled trial failed.

Each cell has its own working directories, Lean processes and checksummed checkpoint. Resume after interruption using the same `run` command. The runner preserves completed observations including errors and timeouts. It rejects a mismatched manifest, environment drift in the recorded fields and changed artifact bytes. `summarize` requires every scheduled cell. Jobs are serial, with starting arm rotated by paper and repetition. Each arm sees the same seed for a given repetition. Keep the case order, budgets and seeds fixed. A retry after changing hardware, implementation or limits is a separately labeled run. Do not append to the old one.

The [larger fragment suite](../claims/) can be prepared with `python benchmarks/study/prepare.py /tmp/fragments.json`. The preparer checks all 29 locked types against independently written readings in Lean and emits only a proof track. Use the same `freeze`, `run`, `summarize` sequence with new paths. It compares stock automation, the pre-change adaptive sweep, the committed current sweep and [unresolved-only refinement](refinement.py). It preserves source anchors privately and assigns opaque IDs. The refinement adapter names the explicit binders, then invokes composition and search only on remaining obligations. Attach a screened index as its first artifact to test retrieval. The 4-hour cap applies to each paper and arm. This full two-gate variant is separate from the [lighter comparison](../compare.py). No throughput or solve count is inferred from preparing the inputs.

### Sharing the audit

Use `python benchmarks/study/prepare.py --shared-audit /tmp/shared.json` or set `"shared_audit": true` in a **proof-only** suite before freezing. The timeout is then a single budget for the entire batch. The runner audits a union of statements once. Each arm, paper and repetition still has a separate fresh generator. Candidate lines are namespaced in separate Lean modules importing only the locked statements. A joint contract imports those modules and runs one fresh batched proof audit, including transitive dependency checks that reject cross-cell proof references. A failing build, missing receipt or invalid lock invalidates the joint result. A missing proposal remains unsolved. The independent-cell mode above isolates failures more precisely.

The shared report gives the entire batch's wall, CPU and maximum individual RSS, each cell's generator time, proposals, usage and counts, and the two common audit times. Staging is included in the batch wall time. There is no valid per-arm allocation of shared verification costs. Do not mix the two modes in a paired speed comparison. Interrupted runs retain private generator checkpoints and rerun both audits. A resumed batch's wall and CPU describe only its final invocation, with resumed cells explicitly marked. Never publish those timings as a cold run. `STUDY_AUDIT=1 python -m unittest discover -s benchmarks/study` exercises the shared pilot.

## Track boundaries

| Track | Supplied to the generator | Criterion for each assigned claim |
|---|---|---|
| `proof` | Gate 1-audited fixed proposition as `statement` | Fresh full proof receipt bound to the original statement lock |
| `translation` | `manuscript` | Fresh Lean checks definitional equality to a hidden reference and audits the equality theorem's transitive axioms |
| `correspondence` | `manuscript` and `candidate` | Boolean `matches` agrees with a withheld label. Abstentions do not earn credit |
| `paper` | `manuscript` | Generated statement passes the translation check, then the proof passes the same audit as the proof track |

Each adapter also sees ordered claim IDs and declared dependency IDs. Use opaque IDs to avoid hints. Here “manuscript” means the supplied excerpt and context for that claim. In [pilot.json](pilot.json) it is **handwritten controlled English containing Lean fragments**. The translation baseline invokes the existing controlled-language parser. It is a positive control for the boundary. It does not solve natural-language autoformalization. Strict definitional equality can reject a correct paraphrase. The correspondence baseline treating absence of risk flags as a positive prediction is deliberately crude. The other classifier attempts definitional equality to an independently parsed reading. Failure to normalize a pair is not proof of inequivalence. A proof of logical equivalence alone would also be insufficient. Two different, provable propositions can both be true.

The proof arm first uses the original `audit_batch` on a clean statement module with no proof source. Generation runs in a separate directory with no reference module, using unmodified Lean `grind` or the pinned adaptive sweep after `intros`. The scorer constructs its own theorem headers against the original propositions. Only returned tactic lines are inserted. For the paper track this is allowed only after successful equality checking. Fresh proof audits require kernel theorem declarations, strict transitive axiom checks, unmodified statement hashes, no conditional assumptions and no refutations. Rejected batches are retried in topological order, retaining accepted earlier proposals. The final census includes failures. The auditor records the dependency closure actually used, regardless of intended edges. Reuse counts distinct checked local theorem names reachable in successful declarations within one trial. Assembly digests, axiom lists, generated proposals and lock hashes are retained. Review, witness and full-paper fields remain unmeasured unless independently supplied.

## New development cases and adapters

Copy the pilot JSON. For the larger frozen inventory, use `"corpus": "v1"` with exact IDs from the [paper catalog](../papers/). For the original exposed pair, `"corpus": "pilot"` forbids all external learning artifacts. Only development cases are runnable. Include the source edition and adaptation details in `source`. Use one case per paper, unique simple ASCII claim IDs, one-line independently reviewed Lean propositions in `reference` and optional `deps` referencing earlier IDs. Every correspondence case requires a valid one-line `candidate` and a boolean `matches`. Preserve negative controls and their discrepancy roles. This harness assumes closed propositions under `import Std`. It does not import a project's solved sources or offer an automatic Mathlib port.

Use `scope: "fragment"` unless an independent reviewer has reconciled a **complete** paper inventory. A `paper` scope additionally requires the name in `inventory_reviewer` and `inventory_sha256`, the SHA-256 of the ordered claims encoded with UTF-8, sorted keys, no ASCII escaping and compact JSON separators. The loader can enforce those fields. A custodian must verify their provenance and the completeness of definitions, statements and prerequisites.

For external automation, declare an arm such as the following. Paths are relative to the suite. An external adapter is one trusted Python file, executed as `python -I adapter.py`. It can explicitly import the staged `scripts/`. Every supplied retrieval, history or model artifact requires the full list of provenance IDs. The runner validates train-only sources against every target using the paper catalog, pins the bytes and stages them as `artifact-0`, `artifact-1` and so on. Supply `type_hashes` on each claim, including its normalized reference, known aliases and equivalent formulations. The [screening utility](../papers/screen.py) creates the artifact descriptor and its `provenance` in the [paper registry](../papers/__init__.py) schema. Use the same normalization for all SHA-256 type hashes. Both the inventory and the provenance must be independently checked. A hash cannot detect equivalents omitted from both lists. Omit artifacts for stateless systems.

```json
{"id":"candidate","mode":"external","commit":"HEAD","adapter":"my_adapter.py",
 "artifacts":[{"path":"train-index.db","sources":["TRAIN_ID"],
   "provenance":{"kind":"index","freeze":"FREEZE_SHA256","papers":["TRAIN_ID"],
                 "types":["NORMALIZED_TYPE_SHA256"],"sha256":"INDEX_SHA256"}}]}
```

Read one JSON object on stdin with `track`, `claims`, `seed`, `pin` and `mode`. Emit exactly one JSON object on stdout. For a proof obligation, return a list of tactic lines after the scorer unfolds the specification. Refer to earlier generated results as `trial_<id>`. An absent proposal is an abstention. The paper track requires both `statement` and `proof`. In the correspondence track return `matches` as a boolean or null. Claims with no proposal can be omitted.

```json
{"claims":{"c1":{"proof":["intros","omega"]}},
 "usage":{"llm_calls":0,"input_tokens":0,"output_tokens":0,"model_cost_usd":0,
          "human_interventions":0}}
```

Models additionally require `usage.model`, `usage.pricing_date` and `usage.ledger_sha256`. Archive the provider usage ledger separately and reconcile billable amounts with it. The counters are supplied by trusted adapters. The runner does not infer tokens, pricing or interventions from traffic. The adapter environment intentionally carries no provider credentials. A metered model service requires a separately provisioned and audited interface. Count all attempted calls and retries. A failed cell without complete usage remains missing, never zero.

**Isolation limits.** Private inputs are projected out of JSON and no prior run outputs, database or solved checkout are copied. Staging is hygiene for trusted adapters. A local process can still see the host filesystem. There is no adversarial sandbox, network firewall or OS-level memory cap here. Do not run untrusted source. For a blinded evaluation use separate offline systems with enforced resource limits and read-only allowlists, independent transport and artifact audits, explicit model cutoff evidence, family-level overlap review, and a custodian who withholds the labels. This runner intentionally has no final-test switch.

## Accounting and uncertainty

A trial starts after staging, before the supervisor, package setup and statement audit. Wall time ends after the independent final check, so for successful full assignments it bounds the time through all verified parents. It is not a per-theorem timestamp. Gate 1, generation (including server setup and shutdown), and verification are also timed separately. CPU covers supervisor and reaped children. Peak RSS in KiB is Linux's largest observed individual process high-water mark, not aggregate physical memory. `LEAN_NUM_THREADS` is an execution setting and does not enforce a CPU quota. A timeout kills the process group. Per-process accounting can be incomplete after a kill. Shared filesystem caches and concurrent jobs persist across cells. Timing comparisons from the pilot are descriptive.

Each paper has equal weight. Repetitions and variants stay together during resampling. The first arm is the baseline for each track. Positive deltas favor the compared arm. `all_assigned` counts trials in which every assigned item passed its track criterion. It never grants a paper or correspondence badge. Capped time charges each incomplete trial the wall cap. `capped_speedup` divides baseline total capped seconds by candidate total. The median joint speedup uses only paired trials with every item successful on both sides. Cluster intervals use 10,000 paired family-bootstrap samples, seed 20261216 and 2.5th/97.5th percentiles. Fewer than ten independent families suppress intervals. The pilot has just **one** family. A missing checkpoint aborts reporting. A recorded error or timeout contributes zero successes for all assigned claims in that trial.

## Independent readers

Keep the run directory private. Export a statement packet first, gather two blinded assessments, then separately release the argument packet. The JSON envelopes hide references, arm names, scores and dispute labels. Assign independent readers, randomize distribution and verify their identities outside this local tool. A reader may still recognize a manuscript or tactic.

```sh
python benchmarks/study/review.py /tmp/pilot-out packet statement /tmp/statements.json
python benchmarks/study/review.py /tmp/pilot-out packet argument /tmp/arguments.json
python benchmarks/study/review.py /tmp/pilot-out score \
  --statements s1.json s2.json s3.json --arguments a1.json a2.json --witnesses witness.json
```

Each reader returns a JSON object containing `reviewer`, `packet_sha256` copied from the packet's `sha256`, and `decisions` keyed by the packet's opaque entry IDs. Each decision gives a `verdict` of `match`, `mismatch` or `unresolved` and nonempty `evidence` locating the judgment in the source. An optional third named adjudicator resolves disagreements. Missing reviews remain unresolved. The scorer reports review coverage separately from agreement. Witness attestations map entry IDs to `{"reviewer":"…","confirmed":true,"receipt_uri":"…"}` after a custodian checks the actual receipts against the hypotheses. Attestations are trusted external evidence, not validated signatures. The count of completed paper trials requires reviewed inventory scope, mechanical success, both kinds of agreement and attested witnesses on **every** claim. Fragments never contribute.
