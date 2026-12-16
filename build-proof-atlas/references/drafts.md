# Interactive Lean drafts

Run `python <skill>/scripts/draft_lean.py PACKAGE Proofs.Trial` once in a long-lived terminal after package setup. Use a trusted Lake package, since Lean can execute elaborators. Assign each worker its own process and module. The process accepts one JSON request per line on stdin and prints one JSON reply per line. For individual checks send full text. The helper sends an incremental UTF-16 edit when the server advertises support. Group up to 256 checks in a `batch` array to share the pre/post package scans. For a single goal or wave use [sweep and portfolio requests](search.md). The file need not exist and the helper never writes the draft.

```jsonl
{"text":"import Std\nexample (n : Nat) : n + 0 = 0 + n := by\n  rfl\n","goal":[2,2]}
{"text":"import Std\nexample (n : Nat) : n + 0 = 0 + n := by\n  exact Nat.add_comm n 0\n"}
{"batch":[{"text":"example : True := by trivial"},{"text":"example : 1 = 1 := by rfl"}]}
{"search":"myLemma"}
{"reset":true}
```

Goal positions are zero-based line and UTF-16 column. Inspect diagnostics for errors and warnings including placeholders. Search returns up to 25 textual candidates in other local source files. Check the suggested module and signature in Lean. EOF or ten minutes idle closes the session. Change the timeout with `--idle SECONDS`.

Rebuild changed dependencies before testing their consumers. Local source, pin, manifest and local compiled module changes restart the session. Send reset after external package or environment changes. For a missing server, timeout, uncertain freshness or unsupported setup, save the candidate and run `python <skill>/scripts/check_lean.py PACKAGE --offline --target Proofs.Trial`. In WSL run the draft helper inside Linux.

Draft diagnostics never count as receipts. Keep the statement lock, independent audit, correspondence review and CI workflow unchanged.
