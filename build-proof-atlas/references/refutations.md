# Checked negations

When a candidate counterexample appears, first check the formalization against the edition, including all inherited hypotheses. Fix mistranslations and repeat Gate 1. A failed tactic, a numerical search result or an example satisfying the hypotheses cannot establish a refutation.

For a locked proposition `Statements.P`, prove `theorem Proofs.counter : ¬ Statements.P` in the pinned package. Use a contract importing the statements and the proof module. Keep the original statement and its Gate 1 receipt. From the paper repository run

```sh
python "$SKILL/scripts/audit_lean.py" lean Contract.lean Statements.P Proofs.counter \
  --target Proofs.Counter --statements Statements \
  --refute evidence/p-statement.json --output evidence/p-negation.json
```

The audit checks that Lean accepts the declaration at type `Not Statements.P`, that it is a theorem and uses only standard axioms, and that the statement fingerprint still matches Gate 1. It checks the same source hashes and hygiene as a proof audit. Do not supply conditional assumptions, a step map or cited axioms. In batch inputs, set `refute` to the Gate 1 receipt path on each negative entry. Receipt paths on the command line are relative to the current directory.

Update the existing claim checkpoint in `project.json`. Keep its current `statement_check`, update the ordinary summary, step, next action and timestamp, and use these fields.

```json
{
  "status": "refuted",
  "statement_check": {
    "package": "lean",
    "expected": "Statements.P",
    "audit": "evidence/p-statement.json"
  },
  "refutation": {
    "audit": "evidence/p-negation.json",
    "case": "At n = 0, both premises hold and the proposed strict bound becomes 0 < 0."
  },
  "lean": "lean/Proofs/Counter.lean"
}
```

Describe the actual boundary case or contradiction. The prose explanation is an interpretation of the checked negation. Remove obsolete positive closure, assembly, assumptions and run metadata. Keep historical receipts separately. If inputs change, re-audit before rebuilding or return the claim to an open checkpoint.

Run `atlas.py build PROJECT`, `atlas.py manifest PROJECT` and `atlas.py review-work PROJECT`. Review the paper interpretation with the author. Investigate each affected dependent, repair or flag any argument relying on the refuted proposition and repeat affected audits. Record the finding on the dependent under `refutation_reviews`, keyed by the refuted claim label. Include the task's `audit_sha256` and a substantive `finding`. A new negation receipt reopens that review. This record cannot close a proof.

CI replays negations using the strict Lean audit and reports them separately under `refutations`. The additional paranoid Challenge/Solution check covers positive closures only. Checked negations never increase the count of proved results.
