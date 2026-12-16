-- Used together with Semantic.lean. Restrict both imports and module prefixes.
namespace RosettaSemantic
open Lean
private def allowed (s : Name) : Bool :=
  !s.isInternal && !s.isImplementationDetail && !s.isAnonymous && !isPrivateName s

set_option maxHeartbeats 0 in
run_meta do
  let env ← getEnv
  let some out ← IO.getEnv "ROSETTA_OUTPUT" | throwError "missing export path"
  let h ← IO.FS.Handle.mk out .write
  let modules : Array Name := #[MODULES]
  let dictionary : Array Name := #[DICTIONARY]
  let train : Array Name := #[TRAIN]
  let forbidden : Array Name := #[FORBIDDEN]
  let names := env.header.moduleNames
  if let some bad := names.find? fun n => forbidden.any (·.isPrefixOf n) then
    throwError "Forbidden imported module {bad}"
  -- Reject any candidate module importing a supervision module, even via a
  -- re-export. Do not assume module order or rely on lexical references.
  if !train.isEmpty then
    let mut tainted : NameSet := {}
    for n in names do
      if train.any (·.isPrefixOf n) then tainted := tainted.insert n
    repeat
      let mut changed := false
      for n in names, d in env.header.moduleData do
        if tainted.contains n then continue
        if d.imports.any (fun imp => tainted.contains imp.module) then
          if dictionary.any (·.isPrefixOf n) then
            throwError "Candidate module {n} imports supervision"
          tainted := tainted.insert n
          changed := true
      if !changed then break
  let mut n := 0
  let mut skipped := 0
  for (name, ci) in env.constants do
    if !allowed name then continue
    let some idx := env.getModuleIdxFor? name | continue
    let modName := env.header.moduleNames[idx.toNat]!
    if !modules.any (fun m => m.isPrefixOf modName) then continue
    let (kind, deps) := match ci with
      | .thmInfo val => ("thm", val.value.getUsedConstants)
      | .defnInfo val => ("def", val.value.getUsedConstants)
      | _ => ("", #[])
    if kind == "" || ci.isUnsafe then continue
    let axs ← collectAxioms name
    if axs.any (fun ax => !#[`propext, `Quot.sound, `Classical.choice].contains ax) then
      skipped := skipped+1
      continue
    let tokens := encode ci.type
    if tokens.size > 2048 then
      skipped := skipped+1
      continue
    let sig ← try
        pure ((← Meta.ppExpr ci.type).pretty 200)
      catch _ => pure (toString ci.type)
    let references := deps.filter fun d => match env.find? d with
      | some (.thmInfo _) => allowed d
      | _ => false
    h.putStrLn ("ROSETTA_DECL " ++ (Json.arr #[
      toJson name.toString, toJson modName.toString, toJson kind, toJson sig,
      toJson tokens, toJson (references.map (·.toString)),
      toJson (deps.map (·.toString)), toJson (axs.map (·.toString))]).compress)
    n := n+1
  h.putStrLn s!"ROSETTA_END {n} {skipped}"
  h.flush
end RosettaSemantic
