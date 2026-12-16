# Mathematical correspondence

Use these checks alongside [the existing blind review, case labels and author decisions](correspondence.md). The default reader and finite search use Python 3.9+ and its standard library. Replay uses the installed project Lean and Lake. The optional Python package `z3-solver` adds symbolic search. Nothing installs a solver, calls a provider, transmits a paper or executes a command specified in project data.

## What a certificate means

Take a closed claim with an ordered prefix of natural or integer quantifiers, input predicate G and output predicate C. An input is a complete assignment, including existential choices. The formal relation checks the following.

1. Both prefixes have the same length, quantifiers, order and types. The correspondence of variables is positional up to renaming.
2. At **every** assignment, the two conjunctions of assumptions are equivalent.
3. At **every** assignment, both output predicates are equivalent, including outside the inputs satisfying G.

[Contract.lean](../scripts/correspondence/Contract.lean) defines these conditions recursively, interprets a row as curried implications, proves the currying lemma and proves `sound` by induction. Even two different provable universal theorems may fail this stronger test. In contrast, a different output formula which is true everywhere can still satisfy it. The certificate observes truth at each row. It does not identify the concepts, computational cost, canonical witness, proof method or intended representation of that truth. The stronger policy flag `controlled_match` also requires a full manuscript parse, conservative structural match, joint input example, clean operation and degeneracy checks, and no detected conflict with other parsed readings. Neither policy grants author approval.

For paired claims the checker renders each AST as controlled sentences, parses them again, checks definitional equality between the resulting formula and the interpretation of the embedded Lean object, and binds the candidate to the project's audited expected constant by `rfl`. The optional coordinate transport requires a separate equivalence proof. It then either proves alignment and the closed bridge, proves nonalignment via distinct quantifier constructors or a concrete assignment, or records a failed replay. Each emitted theorem has an axiom report. A counterexample to alignment need not refute either theorem. A Lean refutation still requires the separate Gate 1 negation audit.

For general Lean types, [Scope.lean](../scripts/correspondence/Scope.lean) runs inside the statement audit. It serializes a logical tree, parses the JSON, reconstructs the expression and checks kernel definitional equality in the original environment. The tree preserves dependent binders, existential lambda applications, lets, implication hypotheses, conjunction, disjunction, negation and biconditionals. Other expressions are references into the original typed leaf table. Pretty labels are display aids. The receipt stores the tree and the existing expression lock. Recreate the leaf table by rerunning the audit. Trees are supplementary. Older receipts, opaque values or unavailable readings have no checked tree. Never describe a fallback prose outline as kernel checked.

## From a manuscript

A complete controlled statement can be authored directly inside a labeled theorem environment. For example,

```tex
\begin{theorem}\label{capacity}
For every natural number n.
For every natural number f.
Define q as (2 times f) plus 1.
Assume n equals ((3 times f) plus 1).
Then q is at most n.
\end{theorem}
```

A second front end accepts a single complete display such as
`$\forall n \in \mathbb{N}, n < 4 \implies n \leq 5$`.
Both routes terminate in a shared typed grammar. They are deterministic alternatives with a common implementation risk. An independently generated formalization provides a separate reading.

The controlled convention uses homogeneous Nat or Int variables, named once in a prefix. Use `For every integer x.`, `There exists an integer y.` or `There exists a natural number n.` followed by optional nonrecursive term definitions, zero or more `Assume ….` sentences and one `Then ….` sentence. Use parentheses for compound operations. The [operator table](../scripts/correspondence/language.py) gives the exact English phrases. Arithmetic uses Lean's truncated Nat subtraction, Euclidean integer division, zero quotient on zero divisor, and remainder equal to the dividend on zero divisor. Exponents are nonnegative literals through 128. With no binder the domain is Nat. A leading implication belongs to the input telescope. Numeric type coercions, arbitrary TeX macros, overloaded functions, unbounded exponents and mixed domains require another reading. The TeX route declines division. A referenced section, convention or implicit definition can still change the author's meaning. Resolve it before claiming manuscript coverage.

The comparison binds project edition, TeX and PDF records, claim excerpt and location, dependency graph, definition source slices, defaults, statement hash, expected declaration, toolchain and manifest. It retrieves candidate conventions and recursively traces TeX references. These excerpts supply review anchors. Only an explicit contract supplies machine semantics. Inspect the full bound sources, including other files, notation, domain restrictions and omitted conditions. Each independent manuscript reader receives all bound TeX. The Lean reader receives the statement and its reachable definitions with comments stripped, together with default operations. Do not include proof solutions, prior assessments or a reference answer in its instructions.

## Run on a trusted project

From the skill directory, the first line works without Lean. Run the installation line only in an existing pinned package with a configured Statements library. It creates new files exclusively, audits them, then updates the drafted checkpoints. Existing statements are skipped.

```sh
python scripts/correspond.py PROJECT
python scripts/correspond.py PROJECT capacity --install lean
python scripts/correspond.py PROJECT --check --save
python scripts/auto_prove.py PROJECT --run
python scripts/atlas.py assemble PROJECT --audit
python scripts/correspond.py PROJECT --check --save
python scripts/atlas.py build PROJECT
```

Use the existing assembly setup for separable projects. With a directly authored Lean package, perform the existing proof audit and repeat the correspondence command on its closure. The search scheduler checks for differences before spending work. Execution reruns the controlled checks before search and after draft assembly. Audited assembly and fresh CI replay them again. A controlled claim that fails the check cannot pass those gates. A free-prose claim can continue with open issues and the normal review procedure. Kernel verification remains versioned separately. CI never starts a model. Static builds render bound evidence without executing Lean. Commit the `correspondence/` records along with the ordinary receipts. Include all of `scripts/correspondence/`, including both Lean files, in a vendored skill.

### Blind readers and adversaries

Use fresh, noncommunicating contexts. Export one view per reader, or supply an explicit trusted adapter executable that reads exactly one JSON request from stdin and emits one JSON response. The executable can use a local model. Obtain authorization before transmitting unpublished material to any external provider.

```sh
python scripts/correspond.py PROJECT capacity --packet paper
python scripts/correspond.py PROJECT capacity --packet alternative
python scripts/correspond.py PROJECT capacity --packet lean
python scripts/correspond.py PROJECT capacity --agent /absolute/path/to/adapter --smt --check --save
```

The adapter is launched five times with a fresh temporary working directory. The first three invocations receive only their own packet. Two adversaries then examine the readings for scope and definition failures separately. Process separation and different prompts provide input blinding. They cannot guarantee model independence or isolate an adapter with machine or network access. Use a trusted stateless adapter with no conversation history, retrieval of other roles, or cross-call caching. For interactive coding agents with no executable adapter, give the exported packets to isolated readers, compare their outputs using the existing clause review, and retain the independent transcripts.

Each response must include `clauses` with nonempty strings for `domains`, `quantifiers`, `assumptions`, `conclusion`, `definitions`, `boundaries`, `dependencies`, `ambiguity`. Include `formalization` as a bare supported Lean expression or null. Include reported `usage.input_tokens` and `usage.output_tokens` if available. Unavailable counts are unknown. The reports retain elapsed seconds, input hashes, readings and clause comparisons. These responses are never executed. Model-proposed comparisons remain conditional on the proposed reading, even with a Lean bridge. Review output for private information before publishing.

### Discrepancies and repair

The deterministic checker screens for binder changes, differences in input and output truth, direct circular hypotheses, unused variables, trivial conclusions, defaults and missing joint witnesses. It enumerates a bounded grid, samples endpoints and seeded random values and tries univariate root probes. Optional SMT queries both directions of each projection and joint feasibility. Only replayed models are reported. SMT unsatisfiability, timeout and missing witnesses have no authority to prove equivalence. The solver is optional and its answers do not change any kernel or axiom policy.

For a trusted fully controlled source, `python scripts/correspond.py PROJECT capacity --repair` can update an isolated one-line Prop definition under Statements. The original must have a current Gate 1 audit, a kernel separation and a complete source-derived replacement. Checkpoints with ambiguous variable correspondence, refutations or nontrivial source structure require separate work. The repair loop edits scope, guards or output, reparses and tests each revision, remembers repeats and falls back to full compilation after a failed validation. The project transaction archives old bytes and checkpoints, recomputes affected manuscript and Lean dependencies, rechecks Gate 1, invalidates closure data, then reruns search within the original scope. A failed transaction restores the statement when no concurrent edit intervened. Old receipts remain for provenance. A new draft still needs full proof integration, audit and independent checking.

Where a named all-universal permutation or a guarded quantifier is intentional, set the claim's `transport_coordinates` to true and inspect the separately proved transport. This is an explicit interpretation choice. Never silently permute alternating quantifiers to obtain a match. Keep unresolved matters visible in the existing comparison queue. No numerical confidence is inferred from agreement, testing, author review or kernel acceptance.
