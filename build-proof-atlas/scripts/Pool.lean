-- Trusted draft service only. The fresh checker never imports this file.
import Lean.Elab.Frontend

open Lean Elab

private abbrev Cache := List (String × Command.State)
private def run (base : Command.State) (text : String) : IO Command.State := do
  let input := Parser.mkInputContext text "RosettaDraft.lean"
  let state ← Elab.IO.processCommands input {} base
  return state.commandState

-- Keys are complete prefixes of generated, top-level declarations including their
-- terminating newlines. Never cache a failed prefix or a speculative example.
private def extend (base : Command.State) (cache : Std.Mutex Cache) (ctx : String) :
    IO (Command.State × Nat) := do
  if ctx.isEmpty then return (base, 0)
  let entries ← cache.atomically get
  let (key, saved) := entries.foldl (init := ("", base)) fun old cur =>
    if cur.1.utf8ByteSize > old.1.utf8ByteSize && ctx.startsWith cur.1 then cur else old
  if key == ctx then return (saved, key.utf8ByteSize)
  let next ← run saved (ctx.drop key.length).toString
  if !next.messages.toList.isEmpty then
    let reasons ← next.messages.toList.mapM (·.toString)
    throw (IO.userError ("Rejected prerequisite or search helper: " ++ String.join reasons))
  let clean := {next with messages := {}, infoState := {}}
  cache.atomically <| modify fun xs => (ctx, clean) :: (xs.filter (·.1 != ctx)).take 15
  return (clean, key.utf8ByteSize)

private def check (base : Command.State) (cache : Std.Mutex Cache) (q : Json) : IO Json := do
  let ctx ← IO.ofExcept (q.getObjValAs? String "context")
  let body ← IO.ofExcept (q.getObjValAs? String "body")
  let t ← IO.monoNanosNow
  let (pre, reused) ← extend base cache ctx
  let u ← IO.monoNanosNow
  let out ← run pre body
  let msgs ← out.messages.toList.mapM fun msg => do
    let sev := match msg.severity with
      | .error => 1
      | .warning => 2
      | .information => 3
    return Json.mkObj [("message", toJson (← msg.data.toString)), ("severity", toJson sev),
                        ("line", toJson (msg.pos.line - 1))]
  return Json.mkObj [("diagnostics", toJson msgs), ("reused", toJson reused),
    ("context_ns", toJson (u - t)), ("body_ns", toJson ((← IO.monoNanosNow) - u))]

private def reply (output : IO.FS.Stream) (id : Nat) (result : Json) : IO Unit := do
  output.putStrLn <| "ROSETTA " ++ (Json.mkObj [("id", toJson id), ("result", result)]).compress
  output.flush

-- As in the Lean REPL, enabling initializers executes trusted imported code.
unsafe def main : IO Unit := do
  let input ← IO.getStdin
  let output ← IO.getStdout
  let line ← input.getLine
  let imports ← IO.ofExcept <| Json.parse line >>= Json.getStr?
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let t ← IO.monoNanosNow
  let ic := Parser.mkInputContext imports "RosettaDraft.lean"
  let (header, _, messages) ← Parser.parseHeader ic
  -- This is the sole import set for the lifetime of this process. As in Lean's
  -- file worker, mark it persistent before sharing it across elaboration tasks.
  let (env, log) ← processHeader header {} messages ic (mainModule := `RosettaDraft) (leakEnv := true)
  unless log.toList.isEmpty do
    let reasons ← log.toList.mapM (·.toString)
    throw (IO.userError ("Rejected imports: " ++ String.join reasons))
  let base := Command.mkState env
  let cache ← Std.Mutex.new ([] : Cache)
  let lock ← Std.Mutex.new ()
  reply output 0 (Json.mkObj [("import_ns", toJson ((← IO.monoNanosNow) - t))])
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let req ← IO.ofExcept <| Json.parse line
    let id ← IO.ofExcept <| req.getObjValAs? Nat "id"
    let _ ← IO.asTask do
      let result ← try check base cache req catch ex => pure (Json.mkObj [("error", toJson ex.toString)])
      lock.atomically <| reply output id result
