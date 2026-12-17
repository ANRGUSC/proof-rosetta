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

### A checked link to the words

[Controlled.lean](../scripts/correspondence/Controlled.lean) is a first-order grammar with typed arithmetic terms and formulas, named binder declarations, positional references, validity checks and an independent Lean semantics. For supported names the generator submits syntax data as a proposed witness. Lean proves `Controlled.denotes text spec`. Concretely, there exists a valid document whose Lean printer produces precisely the given string and whose denotation is the given specification. The printer, arithmetic interpreter and interpretation of quantifiers run inside the trusted Lean environment. The Python parser cannot establish this claim by reporting its own inverse. Changing one word without changing the syntax, or changing the syntax and text while retaining the old semantics, fails replay in the tamper tests.

Lean now proves `Controlled.text_injective` and `Controlled.unambiguous`. Two valid arithmetic documents with the same text have identical syntax and the same structured specification. Each new text certificate requires the Lean decoder to recover the document, with exact regeneration and the structural checks. The intermediate decoder alone is permissive. A binder-free document uses natural numbers, eliminating an ambiguity where the same subtraction could be read as signed. Completeness of decoding for every preliminary well-formed arithmetic tree is open. Older derivation-only receipts need a new replay to earn this claim.

### Default translation

For new claims the agent first attempts Constrained Math English, stored outside the paper. Run `python <skill>/scripts/correspond.py PROJECT CLAIM --install lean` inside the trusted workflow. The installer reads a complete controlled arithmetic statement or supported TeX directly, renders canonical sentences and parses them to generate the target. It also recognizes compact typed real quantifiers. For ordinary prose the agent supplies a complete reading in project.json. For example, the following entry belongs under `work` for a claim with label `min`.

```json
{"min": {"cme": "For every function f (For every set S (For every real x ((x minimizes f on S) implies (x is in S))))"}}
```

For the real profile, prepare a compatible Lake package with the following dependency and update the dependency lock before installation.

```lean
require rosettaMath from git "https://github.com/ANRGUSC/constrained-math-english.git" @ "a77d1fadf780d1f52fc0444b51970194776f908e"
```

Lean must reduce the parser result to a successful reading to elaborate the generated definition. Compare an independent target using `check_iff` as in the companion examples. The explorer labels proposed wording separately from the Lean proof. Open **Review this wording** in the local explorer to approve the statement and its wording together. An edit invalidates the previous approval. The installer skips existing locks. Recheck edited readings against those targets before reapproval. If a complete reading is impossible, document the gap in `work[label].cme_limit` and use the usual independent comparison.

The pinned [Constrained Math English package](https://github.com/ANRGUSC/constrained-math-english/tree/a77d1fadf780d1f52fc0444b51970194776f908e) includes this arithmetic snapshot and a separate real profile with a structural parser round-trip theorem, compact layout and unique denotation. It supports real predicates and functions, limits, continuity, convergence, finite probability laws, expectations and constrained global extrema. Use the pinned package to verify and archive independent readings. These supplementary proofs do not set the arithmetic policy flag or replace statement locking, source review, axiom audit or final replay.

The implementation records two distinct cases.

* **Exact** means that the string is the extracted theorem body, after stripping the environment, title, label and surrounding whitespace. Each sentence occupies one line with LF separators. Every operation is parenthesized. Binder names are one ASCII letter followed by zero or more digits. A manuscript may contain exactly this wording.
* **Canonical** means that Lean checked the reconstructed controlled English. The source has different formatting, abbreviations, an alternative reading or TeX. Connecting that source to this particular rendering remains external. A missing text witness means that even this additional claim was not established.

The strongest route is to author the normative statement directly in canonical form. Save the actual replay source and compare the string literal to the manuscript. A short example follows.

```tex
\begin{theorem}\label{capacity}
For every natural number n.
For every natural number f.
Assume (n equals ((3 times f) plus 1)).
Then (((2 times f) plus 1) is at most n).
\end{theorem}
```

The exact claim still depends on the designated source edition, extraction, binder alignment, grammar, arithmetic conventions, Lean elaboration, kernel and reported axioms. The standard axiom allowlist is unchanged. The text derivation can depend on propext, Classical.choice and Quot.sound through definitions. A checked reading cannot establish whether the author intended a different definition elsewhere, whether the paper has a typo, or whether two predicates with the same extension refer to the same mathematical idea.

### Domain-sensitive explanations

When an output differs, record which side admits the assignment and prove its membership status in Lean. Retain an admissible counterexample even if an off-domain one occurred first. When all found differences are outside both guards, try a second theorem, `onDomain`. It requires equivalent guards everywhere and equivalent outputs on every admitted assignment. The theorem `onDomainSound` implies the same closed proposition. A failed auxiliary proof leaves the original separation intact. An auxiliary success explains the difference without changing the primary result. Such a difference does not yield an automatic replacement.

The default scheduling policy requires the stronger relation. If the normative contract explicitly concerns only admissible assignments, set the affected work entry's `correspondence_domain` to `"admissible"`. Run `correspond.py PROJECT --check --save` first. Only a separately proved restricted bridge on a controlled source permits scheduling under that setting. Fresh checks repeat it at execution, assembly and CI. The strict result remains separated and the direct-match field remains false.

For a natural universal telescope versus a signed one, `liftNat` embeds the former in the integers by accumulating nonnegativity guards and evaluating its original arithmetic at the natural coordinates. `liftNatSound` proves the interpretation correct. The engine first looks for an admitted negative coordinate in the signed version. Otherwise it attempts an on-domain equivalence proof for the embedding. A difference between signed and truncated subtraction can still defeat this proof. Unsupported existential and mixed-sort embeddings remain open.

### Why broader intent cannot be certified from text alone

One statement can have multiple consistent readings under different conventions. For example, an unstated lower bound on a modulus or a quantifier over time before a stopping event changes which cases are admissible. If two intended specifications give rise to the same manuscript bytes, a procedure reading just those bytes has identical input in both situations. Choosing one will be wrong in the other. Even after fixing a formal language, equivalence for arbitrary integer polynomial constraints subsumes deciding Diophantine solvability. A sound incomplete proof procedure, evidence of non-equivalence and an explicit unresolved result are necessary. The supported fragment is a useful lower bound, with no claim of maximality.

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

Use the existing assembly setup for separable projects. With a directly authored Lean package, perform the existing proof audit and repeat the correspondence command on its closure. The search scheduler checks for differences before spending work. Execution reruns the controlled checks before search and after draft assembly. Audited assembly and fresh CI replay them again. A controlled claim that fails the check cannot pass those gates. A free-prose claim can continue with open issues and the normal review procedure. Kernel verification remains versioned separately. CI never starts a model. Static builds render bound evidence without executing Lean. Commit the `correspondence/` records along with the ordinary receipts. Include all of `scripts/correspondence/`, including all three Lean files, in a vendored skill.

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

The deterministic checker screens for binder changes, differences in input and output truth, direct circular hypotheses, unused variables, trivial conclusions, defaults and missing joint witnesses. It enumerates a bounded grid, samples endpoints and seeded random values and tries univariate root probes. For scaled squares it also tries continued-fraction convergents and linear congruences to lift a close approximation through a multivariable affine form. Optional SMT queries both directions of each projection and joint feasibility. Only replayed models are reported. SMT unsatisfiability, timeout and missing witnesses have no authority to prove equivalence. The solver is optional and its answers do not change any kernel or axiom policy.

For a trusted fully controlled source, `python scripts/correspond.py PROJECT capacity --repair` can update an isolated one-line Prop definition under Statements. The original must have a current Gate 1 audit, a kernel separation and a complete source-derived replacement. Checkpoints with ambiguous variable correspondence, refutations or nontrivial source structure require separate work. The repair loop edits scope, guards or output, reparses and tests each revision, remembers repeats and falls back to full compilation after a failed validation. The project transaction archives old bytes and checkpoints, recomputes affected manuscript and Lean dependencies, rechecks Gate 1, invalidates closure data, then reruns search within the original scope. A failed transaction restores the statement when no concurrent edit intervened. Old receipts remain for provenance. A new draft still needs full proof integration, audit and independent checking.

During authorized autonomous work use `python scripts/auto_prove.py PROJECT --run --repair-controlled`. The scheduler replans after each successful transaction and tracks previously attempted locks and proposals. This route only rewrites selected drafts with an exact text witness, a kernel discrepancy, clean source assumptions, no conflicting context, and no stored model readings. Every affected checkpoint must also be a selected draft. It retains a reason for deferrals. The single-claim repair command can handle noncanonical sources such as controlled TeX when the interpretation has been resolved. Search never changes a statement in response to proof failure.

Where a named permutation of the initial universal block or a guarded quantifier is intentional, set the claim's `transport_coordinates` to true and inspect the separately proved transport. This is an explicit interpretation choice. Never silently permute alternating quantifiers to obtain a match. Keep unresolved matters visible in the existing comparison queue. No numerical confidence is inferred from agreement, testing, author review or kernel acceptance.

### Independent replay in paranoid CI

For toolchains with Lake's additional kernel checks, the verifier exports the named Solution theorems (or underlying proof declarations for a direct package) and their transitive dependencies. It fails on absent roots, a rejected export, an unsuccessful external checker, or a changed export. The receipt records the declarations, source modules and export digest. A successful replay is about the supplied declarations. Keep the separate challenge/solution audit and source bindings. The optional [standalone trial](../../benchmarks/correspondence/checker_trial.py) exercises representative correspondence certificates. It requires a host with working Bubblewrap for the multi-kernel tier.

## Research profile

Use the companion revision `b99a6cbacc415ca1620e2212a8cc8334a71fe363` in place of the real profile pin above for projects requiring the research vocabulary. It also supports the previous real grammar. Keep historical manifests unchanged. For example, add this entry to the work dictionary for a new claim.

```json
{"square": {"cme_profile": "research", "cme": "For every real x (Let f be (Map y to (square of y)) ((derivative of f at x) equals (2 times x)))"}}
```

Build `RosettaMath.Receipt` and run `python research.py TEXT --save Reading.lean` in the trusted companion checkout first. Check the canonical text it prints and compare the resulting target with an independent formulation. Use the same installer as above. It proposes a tree and requires Lean to check canonical spelling, tree validity and interpretation. Check domain assumptions explicitly, including differentiability and positivity. Recheck both before proof generation and after assembly. The exact text guarantee starts at the canonical spelling. Compact input is normalized by Python. A profile change invalidates author approval.

[The TINA and Markov examples](https://github.com/ANRGUSC/constrained-math-english/tree/b99a6cbacc415ca1620e2212a8cc8334a71fe363/papers) separate closed readings from context-dependent formulas and reverse outlines. Only the first may enter this installer. Keep the others as clearly identified review evidence with the missing constructs recorded.
