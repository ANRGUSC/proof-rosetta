# Parallel Lean drafts

Use a trusted offline Lake package and current Gate 1 receipts. The pool searches for candidates. Only the ordinary fresh checks, local audits, manuscript comparison and independent verification can establish the corresponding claims.

## Running and reusing the pool

From the skill directory, run a single search or leave the process running for multiple requests.

```sh
python scripts/auto_prove.py PROJECT --run --workers 0
python scripts/auto_prove.py PROJECT --run --serve --backend shared --workers 4 --memory-mb 4096
```

In service mode each line of standard input is a JSON request. Each line of standard output is a JSON reply. Close standard input to release the process. Logs go to standard error.

```jsonl
{"claims":["lemma:bound","lemma:overlap","thm:parent"]}
{}
{"reset":true}
```

An empty object repeats the command's selection. Include the outstanding prerequisites in a subset. The service respects the command-line selection, project scope and paused work. The planner rereads claims and Gate 1 receipts for every request. The coordinator checks the plan again before returning. A reset discards resident Lean state. Use a fresh history, index and process per independent experiment.

A Python driver can use `with auto_prove.DraftPool() as pool:` and pass `pool=pool` to `auto_prove.execute`. Use `auto_prove.plan(root, claims)` before and after each search and compare the plans just as the command-line driver does. The API accepts a trusted plan. It does not authenticate arbitrary dictionaries.

## Execution choices

- `--backend auto` uses the language server for short single-lane plans (at most two waves) or when the admission budget falls below 1,152 MiB. This lets simple goals close before loading search helpers. Other plans use a shared Lean service. An incompatible service launch falls back to one language server. Inspect `pool.backend` and `pool.fallback`. An explicit `shared` startup error is returned to the caller.
- `--backend shared` runs one pinned Lean process with one imported environment. Lean tasks execute isolated branches with a bounded number of outstanding requests. Logical lanes and native runtime threads are different quantities. `--backend lsp` uses a separate incremental document and server per active lane. Use it for older toolchains or diagnosis. Both routes keep the final checker separate.
- `--workers 0` is the CLI default. It estimates concurrency from the width of the graph, with one lane per 16 tasks in quick mode or six in full mode. A positive argument requests up to 64 lanes. CPU affinity, Linux cgroup v2 limits when visible, graph width and available memory can reduce admission. Actual graph concurrency can be lower or higher than the widest topological wave. The report includes `workers_requested`, `workers`, `threads` and `peak_busy`.
- `--lean-threads 4` decouples native Lean runtime concurrency from the number of draft lanes. For example, compare one batched request at a time against four concurrently outstanding requests, both on a four-thread shared runtime. If the thread count, imports and locks stay fixed, the service can resize the active lanes without reloading its base. Omit this flag with the LSP backend.
- `--memory-mb` is an **admission estimate in MiB**, with a minimum of one lane. The default uses 75% of estimated available memory. Initial estimates reserve 640 MiB plus 96 MiB per shared lane, or 768 MiB per language server. These estimates may substantially understate large imports. Below 512 MiB available, the coordinator drains active jobs before assigning more. In automatic mode, a resident pool is released before a fresh verification if available memory has fallen below 1,024 MiB for quick search or 1,536 MiB for full search. This is reported as `released_before_check`. Provide operating-system isolation for hard limits. Budget additional memory for the independent checker when retaining a warm pool.
- Use `--quick` to try the short portfolio on both signs of each claim. Omit it to refine stalled goals with retrieval, composition and individual search. Keep a separate correspondence review and use the refutation procedure for any negation candidate.

## Why this design

Lean's [frontend](https://github.com/leanprover/lean4/blob/611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9/src/Lean/Elab/Frontend.lean) supports processing commands from an existing command state. [Lean REPL](https://github.com/leanprover-community/repl) and [Pantograph](https://github.com/leanprover/Pantograph/blob/dev/doc/repl.md) motivate retaining a session while branching from an unchanged state. This implementation uses the project's pinned Lean APIs directly, with no additional runtime dependencies.

1. A private [Lean driver](../scripts/Pool.lean) loads the statement import set once. Full mode also imports the tactic helper prerequisites. Lean marks this single lifetime-long base environment persistent before sharing, avoiding reference count traffic on the imported state. Like other REPLs it enables initializers in its executable entry point. This executes trusted import code and is unsuitable for untrusted packages.
2. The coordinator chooses the longest remaining dependency path first, with a stable ID tiebreaker. A lane prefers jobs with shared dependencies. All idle lanes can take pending work. Completion immediately releases ready dependents even when slower siblings are running. Examples share an edit only when their **entire transitive dependency sets coincide**. The prior scheduler combined prerequisite sets within a wave, so one example could see an unrelated sibling's helpers. Bulk edits are capped at 64 claims plus their negations. Batch size adapts to measured elapsed time.
3. Each request extends the longest matching immutable command-state prefix. The bounded cache retains up to 16 complete, diagnostic-free generated prefixes. It compares actual text including declaration boundaries. It never stores the body being searched. Parallel requests can redundantly extend the same prefix on a cold miss. Each speculative body is elaborated in a separate [Lean task](https://lean-lang.org/doc/reference/latest/IO/Tasks-and-Threads/) and discarded. The tactic portfolio also restores saved tactic states within an individual branch. There is no cross-process copying of interpreter closures, persisted proof-state image, or fork of a multithreaded runtime.
4. Only completed draft declarations in the dependency closure can be re-elaborated as context for a parent. Their independent audit is still pending. Concurrent results are assembled in plan order. An unproved or failed prerequisite blocks its descendants. A failed transport or a timeout discards outstanding work on that failed service. The scheduler retries affected claims individually once. Completed unrelated work stays in the coordinator. A second failure is an explicit error. There is no recovery of in-memory drafts after loss of the Python coordinator.
5. A new pinned Lean process rechecks the assembled declarations against the expected target propositions and prints transitive axioms. Any failed check or warning rejects the assembly. This checker does not load the pool or portfolio helper. A package or statement change invalidates the run. Local source files, pins, manifests and compiled local artifacts are watched. Keep external packages, plugin code and the toolchain fixed during a session. Restart on changes to those inputs. No draft changes claim status.

We deliberately retain Lean's own compiled module loading and native task scheduler. Reusing serialized snapshots across compiler versions risks invalid state and stale imports. Independent process replicas have separate mutable heaps even when the OS shares mapped file pages. A single service instead shares imported declarations and extensions, at the cost of a larger failure domain. The implementation schedules independent goals. Within one goal, successful tactic branches already short-circuit the ordered portfolio. It does not launch duplicate speculative searches for the same goal or claim cross-machine work stealing.

## Diagnostics and limitations

The `pool` field reports wall time for search and for the independent process. `startup_s` includes toolchain lookup, Lake, driver elaboration and `import_s` for statement imports in the shared service. For successful shared requests, `rpc_s` sums time from Python serialization through delivery of the reply. `rpc_other_s` subtracts Lean's measured context and body processing and thus includes queueing, scheduler and transport costs. These sums, `body_s` and `context_s` overlap across concurrent lanes. For LSP, `startup_s` sums server launches through initialization. `opening_s` includes imports and the first edit through diagnostics. `scan_s` sums the LSP package snapshot scans. `context_hits` counts nonempty prefixes reused, including partial hits. `starts` counts successful shared startups or LSP starts. Byte counts describe transport payloads, excluding LSP framing. They are unrelated to billed model tokens. Check `retries`, individual errors and blocked descendants before deciding to escalate.

See [the scaling experiment](../../benchmarks/pool.md) for measurements, caveats and reproduction commands.
