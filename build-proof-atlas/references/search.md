# Automated proof search

Use Python 3.9+ and the project's pinned Lean and Lake. The live search tests use Lean 4.36. No network service, LLM key, Lean plugin, or extra Python package is required. Run only on trusted packages and inputs. Lake files, imports and tactics can execute code. Keep the project and its dependencies stable during a run.

## From Gate 1 to a checked draft

Run these from the skill directory. Substitute the actual project path.

```sh
python scripts/auto_prove.py PROJECT
python scripts/auto_prove.py PROJECT --run --quick --draft-heartbeats 10000
python scripts/auto_prove.py PROJECT --run --batched
python scripts/auto_prove.py PROJECT --run --workers 2
```

1. Bind the manuscript and run the usual Gate 1 batch first. Store each receipt in the claim's `statement_check` checkpoint. Build imports offline. The planner reads `project.json` and the reader dependency graph. It validates current receipts and input hashes, honors paused or single-claim scope, lists blocked claims and rejects cycles. The plan gives each wave in critical path order. A shared shape is a suggestion to consider a named helper after checking quantifiers, constants and definitions.
2. Compare the plan's `reading` and `review` with the paper. Check domain, units, strict bounds, witness dependence and each implication. Resolve discrepancies before running search. Select a subset with positional claim IDs after PROJECT, including any outstanding prerequisites. The scheduler supports a single standard-layout package per run. Keep legacy, conditional, custom-layout or unsupported work on the existing handoff, targeted build and audit path.
3. A second reader can independently write a JSON object mapping IDs to controlled readings. Supply it with `--readings readings.json --run`. An example reading is shown below.

   ```json
   {"lemma:bound":"For every `n : Nat`\nAssume `n > 0`\nShow `1 ≤ n`"}
   ```

   Use one clause per line and unqualified syntax only where it resolves in the statement imports. The grammar supports For every, There exists, Assume and Show with backtick-delimited Lean fragments. A fresh Lean process checks definitional equality of the reconstructed proposition and the locked definition before search. Unsupported syntax or an unequal reading stops that check. The automatic rendering is a lexical aid and may not parse back. A round trip through the same source cannot independently validate the translation from the paper. Keep blind review and witness requirements.
4. Use `--quick` for the cheap sweep alone. Both profiles try the statement and its negation as separate examples. Only completed prerequisites enter a parent draft. A negation candidate goes through [the refutation procedure](refutations.md). A failed attempt never establishes a counterexample. The [Lean worker pool](pool.md) uses automatic sizing by default. Use `--serve --run` for repeated searches, `--workers` for a concurrency ceiling and `--memory-mb` for an advisory budget. The shared driver branches from a single imported environment. Use `--backend lsp` for separate incremental language servers. The coordinator assembles results in plan order and launches a fresh checker.
5. In a full run, failures also trigger a local premise search and a bounded tactic search. The first miss can take longer because the index is built lazily. The default database and history live in `.lake/rosetta`. Keep these local as they contain statement text, paths and diagnostics. Use `--history FILE` for an isolated experiment, and a fresh database for blind tests. An unavailable SQLite FTS5 module disables automatic retrieval. To explicitly index additional sources, see below.
6. The result contains a draft assembly, statement locks, standard axiom lists, unfinished goals and review flags. A fresh process rechecks the assembled positive declarations against the exact propositions and prints transitive axioms. Search results never change project status, issue receipts, or approve a correspondence. Integrate successful scripts as separable modules, bind witnesses and run the normal independent `audit_lean.py` batch, `atlas.py assemble --audit` when appropriate, comparison, release and CI checks. Check each statement hash against Gate 1. Never copy the search helper into the audited package.

## Interactive work on harder obligations

Start [draft_lean.py](drafts.md) once. Supply a theorem header without the proof delimiter. Import only the modules available in the project. Each request is one JSON line.

```jsonl
{"sweep":{"headers":["example (n : Nat) : n < n+1","example (p : Prop) (h : p) : p"]}}
{"portfolio":{"header":"theorem flip (p q : Prop) (h : p) (g : q) : q ∧ p","candidates":["constructor","assumption"],"depth":3,"verbose":true}}
{"portfolio":{"imports":"import Std","header":"theorem exampleBound (x y : Nat) : x ≤ x + y","history":"work.db"}}
```

The sweep uses Lean's first successful complete tactic branch for each example in a single edit. The portfolio evaluates candidate strings on restored tactic states inside the virtual document. Every expansion backtracks to its parent. Unknown tactics are skipped. The beam retains positions with fewer and shorter goals, deduplicated by printed goal state. Printing can conflate states and lose search opportunities. Limits default to depth 2, width 2 and 42 attempts. For failed routes inspect the short next goal or request verbose traces. Branch states live only during one search. Server snapshots reuse common document prefixes between searches.

Set `suggest` to true for exact? and apply? after cheap search stalls. The latter can report an admitted goal while suggesting incomplete steps. The helper checks the instantiated expressions for unresolved variables and admissions before accepting a candidate. For optional LeanHammer use an already installed, toolchain-compatible import and `hammer: true` in the portfolio. Check the project's network policy and the selected version's behavior first. No hammer is installed automatically. Replay suggested steps without search instrumentation. A suggestion that cannot pass the original audit stays open.

## Choosing a search budget

Use `--batched` on larger waves before individual branching. It tries the initial positive and negative sweep with a per-example budget of 10,000 heartbeats, passes only unresolved positives without a negation lead to an induction and case-split wave, and queries the index on the survivors. It uses a supplied index or the package's default semantic database, leaving construction of a missing lexical index to a full search. With no database the structural pass still runs. Partial results retain the original goal order. On retry, the worker preserves explicit binder names when unfolding a statement so that induction and case splits can refer to the variables. For implicit, ambiguous or unsupported groups it falls back to anonymous introduction. Re-run remaining goals with the ordinary portfolio before treating an unresolved goal as difficult. When comparing runs, use separate empty histories. A failed bounded attempt can reflect budget exhaustion.

`--quick` runs the initial sweep only. Both switches are optional and mutually exclusive. `--draft-heartbeats N` accepts 1,000 to 200,000. It sets the initial draft budget and, in batched mode, both follow-up draft budgets. It never modifies the assembled proof, checker, import configuration or audit limits. Without the switches the original unbounded-by-CLI workflow remains available. JSONL sweeps take a numeric `heartbeats` field. See the [controlled comparisons](../../benchmarks/REPORT.md) for time, completion and scope.

## Index and reuse

```sh
python scripts/premises.py work.db PACKAGE PACKAGE/.lake/packages/mathlib/Mathlib OTHER_PAPER/Routine
python scripts/premises.py work.db --goal '(a b : Nat) : a + b = b + a'
python scripts/auto_prove.py PROJECT --run --index work.db
```

Use only existing directories. Include the matching toolchain's src/Init and src/Std for core lemmas when available. A refresh syncs the complete list of roots, including removals. The index uses lightweight source parsing, approximate namespaces, normalized explicit binders, signature structure, operator and hypothesis tokens, and textual references from nearby proofs. It can miss notation, section variables and generated declarations. Results include locations for reading analogous proofs. The index never imports another paper or copies an unverified assumption. Resolve candidates in the target context, port applicable helpers explicitly and check them independently. Exclude solved copies, private answers, past history and downstream modules from prospective evaluations.

### Live elaborated goals and proof reuse

Build an [elaborated index](semantic.md) in the pinned Lake package when many goals share the same imports. The following small standard-library example needs no training downloads. Use a new output path.

```sh
mkdir -p .lake/rosetta
python /path/to/build-proof-atlas/scripts/semantic.py build .lake/rosetta/semantic.db \
  --imports Std --modules Init.Data.Nat Init.Data.Int Init.Data.List \
  --train-modules Std.Data.DTreeMap Std.Data.DHashMap --train 480 --transfer
```

The CLI detects the default file automatically. Give an interactive portfolio the path as its `index` field. The index is read-only during search. Using the wrong toolchain or an index containing unavailable modules can waste attempts. Rebuild on pin, trusted import or training-source changes. Retrieval cannot add an import or a proof to the independent checker.

The initial sweep avoids opening a database. Only stalled positives with no negation candidate enter `refine`. It queries the live targets after the introductions in one transaction, then tries specializations, bounded groups of actual theorem dependencies, joint rewrites and structural induction. An arithmetic parent can use two new facts by rewriting a difference and applying a sign lemma. The scheduler supplies only its prerequisite closure. The retrieved names guide ordinary Lean unification. A name, graph edge or matching fingerprint proves nothing by itself.

On remaining goals use `mode: "best_first"` to keep promising siblings across depths, or `mode: "beam"` for breadth by depth. Depth, width and attempt limits still apply. Each result is a draft. The optional `heartbeats` field of a sweep restricts each draft example's search budget to a positive value between 1,000 and 200,000. Raise the budget or retry without that field when a promising path times out. Independent checking always uses ordinary declarations without search options. On failure, pass the compact `reasoning_context` to the next mathematical step. It contains a goal, at most one residual and selected types and dependency names. It can include private mathematical text. Keep it within the project's approved context.

The history ranks only currently allowed tactics. It stores normalized signatures, routes, failures, intermediate goals and measured costs. Within a scope, a smoothed score for operator families transfers weak evidence across first actions and tactic classes. Exact shape wins carry more weight. Failed top-level actions receive a penalty. A closed path credits its first action. Intermediate progress alone is inconclusive. Only the scores affect ordering, and historical tactic text is never appended to the allowed list. Sweeps record shared time because their individual tactic durations are unavailable. Repeated failures lower priority, and identical intermediate states stop expanding. Use the existing `atlas.py attempts` log for mathematical lessons and handoff. Split only when the remaining step is a reusable fact or a substantial independent argument with a clear assembly step. Keep short calculations inline.

## Design references

| Work | Choice in this implementation | Boundary |
|---|---|---|
| [proof-finder](https://github.com/NousResearch/proof-finder) and [proof-finder-mcp](https://github.com/rohanarun/proof-finder-mcp) | Lock the target first, try negative controls early, then recheck independently. | Existing Proof Rosetta audit receipts remain authoritative. No external prover is required. |
| [Pantograph](https://github.com/leanprover/Pantograph/blob/dev/doc/repl.md), [Lean REPL](https://github.com/leanprover-community/repl/tree/a82fa1a9e4bbfb669e9d2c36dab876dd0aa68b68), [lean-lsp-mcp](https://github.com/oOo0oOo/lean-lsp-mcp/blob/main/docs/tools.md) | Keep imports warm. Restore tactic states inside Lean for branching. Use incremental UTF-16 edits and multi-goal transactions. | No serialized proof-state handles across server restarts. A change to watched inputs drops the session. |
| [LeanHammer](https://github.com/JOSHCLUNE/LeanHammer) and [premise selection](https://arxiv.org/abs/2506.07477) | Rank local candidates before heavier reasoning. Permit an installed hammer as a late tactic. | No premise server is started. The hammer path has not been benchmarked. |
| [LeanSearch v2](https://arxiv.org/abs/2605.13137) and [Lean Graph Search](https://arxiv.org/abs/2610.22339) | Look beyond one symbol or lemma name. Score the conclusion, context, structural similarity and reference edges, and supply named dependencies to parents. | Textual edges are approximate. Whole-proof neural retrieval and graph search over elaborated expressions remain research directions. |
| [lean-ir-tool](https://github.com/pengzhang91/lean-ir-tool) | Reconstruct a small controlled reading and test it in Lean. | Here only the outer clauses are verbalized. This is not the full IR grammar. |
| [InVeil](https://github.com/verse-lab/InVeil), [formal-papers](https://github.com/google-deepmind/formal-papers) and [fast-lean-prove](https://github.com/ANRGUSC/fast-lean-prove/tree/fb3c18d1d0eafdfbd7920ba071e6ed6787d9fe9e) | Reuse checked background theory. Separate independent branches and measure through parent assembly. | Reuse requires matching definitions, trusted imports and a new local audit. |
