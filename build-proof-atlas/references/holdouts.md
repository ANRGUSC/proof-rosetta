# Independent held-out tests for a statement

A proof of `∀ n : Nat, n < 4 → n ≤ 4` still works if someone changes the premise to `n < 3`. But the second statement no longer covers 3. A reviewer who saw only the paper can catch that restriction with one example. Mutation testing asks a second question. Which other changes would these examples miss?

Use [holdouts.py](../scripts/holdouts.py) for optional, local checks on one audited arithmetic claim. The command leaves the project, proofs, reviews, scheduling and badges alone. Use Python 3.9+ and an already built, trusted Lake package with its pinned Lean release installed. No model, solver or web service is involved.

## Keep the tests independent

Choose a reviewer who has not seen the candidate, prompts, proof attempts or earlier verdicts. Work outside the proof author's checkout. The reviewer needs only the script distribution, a paper packet and the instructions below. Keep the suite private until the audited target is locked and the proof author's work is frozen. Do not give the author, search agent or retrieval index access to the reviewer’s directory.

All commands below use `H=/path/to/build-proof-atlas/scripts/holdouts.py`. Run them in the appropriate person's working directory. Substitute the project directory for `PROJECT` and the claim label for `base`.

**1. The coordinator sends a paper packet.** This can happen before formalization starts.

```sh
python "$H" packet PROJECT base > paper.json
```

Check the packet before sharing. It includes **all bound TeX**, the claim excerpt and its location. Keep confidential papers with authorized readers. Remove any prior answers from the review context. If the manuscript itself discloses a target or important definitions are missing, document the limitation.

**2. The reviewer writes and seals private tests.** For the example above, save the following as `tests.json`. Supply a rationale tied to the paper for every row. In a real review choose fresh values, including endpoints, interior cases, exclusions, and counterexamples to plausible misreadings.

```json
{
  "prefix": ["∀ Nat"],
  "cases": [
    {"args": [3], "guard": true,  "output": true, "why": "Last admissible input since n < 4"},
    {"args": [4], "guard": false, "output": true, "why": "Excluded input, but the output includes equality"}
  ]
}
```

The ordered prefix uses `∀ Nat`, `∃ Nat`, `∀ Int` or `∃ Int`. All binders must have the same domain. Each assignment supplies an integer for every binder in order, including proposed existential choices. `guard` is the conjunction of all leading premises (true when absent). `output` is the conclusion evaluated **even at excluded inputs**, following the [strong correspondence relation](semantic-checks.md). Use 1–64 distinct assignments, at most 16 binders and at most 24 decimal digits per value. A binder-free proposition takes one empty assignment. Skip this experiment when the paper does not determine a meaningful oracle.

```sh
python "$H" seal paper.json tests.json private.json > commitment.json
```

Only send `commitment.json` to the coordinator. Keep **both** `tests.json` and `private.json` private. The latter contains a fresh random salt and the full suite. The command refuses to overwrite it. Retain the original public commitment in a dated record.

**3. The coordinator freezes the audited target.** Do this before receiving the private suite, at Gate 1 or on the final claim. Use a final closure to test the finished artifact.

```sh
python "$H" freeze PROJECT commitment.json > frozen.json
```

Record `frozen.json`, the project revision and the version of this tool with the reviewer before reveal. This binds the commitment, audited inputs and arithmetic reading. A changed paper, receipt or target requires a fresh freeze. A digest alone cannot prove who wrote a test, who saw it, or when.

**4. An evaluator checks the frozen revision.** After the reviewer verifies the recorded commitment and freeze, transfer `private.json` to the evaluator. Use a trusted copy of the tool. Keep the report private until the evaluation ends because even diagnostic output can reveal test information.

```sh
python "$H" run PROJECT frozen.json private.json > report.json
```

## Interpret the report

- `holdouts.passed` counts assignments with the expected prefix, guard and output. A prefix mismatch fails every case. Review `failures` against the numbered rows in the private suite. A failed baseline suppresses mutation scoring.
- `mutations.total` counts distinct attempted edits. Inspect `results` for each changed statement. `detected` means a valid edit broke at least one expectation. `invalid` covers evaluation limits or rejected Lean replays. `survived` means these tests did not distinguish the edit. Review survivors for missing tests or equivalent changes. The detection fraction is detected divided by **total minus invalid**, undefined when no valid mutants remain.
- Exit 0 indicates the baseline passed with no invalid mutants. Surviving edits are diagnostic. Exit 1 indicates a failed baseline or invalid mutants when a report is produced. Missing tools, stale locks, broken commitments, unsupported targets and failed baseline replay abort without a score.

The example has six mutations. Five are detected. The weakened bound `n ≤ 5` survives because both examples meet it. An input of 5 with both fields false would distinguish it. After seeing results, treat additional tests and reruns as development work. Reserve a fresh independent suite for a new held-out claim.

## What is checked

The tool reuses the [controlled arithmetic parser](../scripts/correspondence/language.py) for a direct `Prop` definition in the audited statement module. It asks Lean to check definitional equality with the imported constant and to prove the observed ground guard and output values by decision. The Python harness compares those observations and the ordered binders against the private expectations. Unsupported definitions, mixed types and general mathematical structures require ordinary correspondence review.

After a passing baseline the tool flips individual quantifiers, drops premises or conjuncts, changes comparisons and increments constants. It tries up to 32 distinct edits in deterministic order, setting `truncated` when more exist. Edits are generated independently of the private rows. Lean must accept each changed proposition and the observations used for scoring. No proof of the mutated proposition is required. Rejected batches are split to isolate failures. Prefix changes count as structural detections, separately identifiable by `first_difference.field`. The checks use the existing offline Lake runner and axiom policy.

A high score cannot establish interpretation, exhaustiveness, nonvacuity or theorem truth. No review decision follows automatically. For reproducibility retain all files and rerun on the same revision in a trusted environment. The public [regression fixture](../tests/test_holdouts.py) demonstrates the mechanics and has no blind-evaluation status.
