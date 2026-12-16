-- Injected into a virtual draft only. Never import this in a proof or audit.
namespace ProofRosettaDraft
open Lean Elab Tactic

private def goalsText : TacticM String := do
  let goals ← getUnsolvedGoals
  let pp ← goals.mapM fun g => do return (← Meta.ppGoal g).pretty
  return String.intercalate "\n" pp

private structure Node where
  saved : Tactic.SavedState
  path : Array String
  score : Nat

-- Branches share elaborated imports, theorem header, local context and tactic prefixes.
elab "atlas_portfolio " depth:num width:num budget:num best:num xs:str,+ : tactic => do
  let roots ← getUnsolvedGoals
  let initial ← goalsText
  let start ← Tactic.saveState
  let mut frontier : Array Node := #[⟨start, #[], 0⟩]
  let mut seen := #[initial]
  let mut trace : Array Json := #[]
  let mut solution : Option (Array String) := none
  let candidates ← xs.getElems.mapM fun x => do
    let t := x.getString
    return (t, Parser.runParserCategory (← getEnv) `tactic t)
  -- A beam expands one depth at a time. Best-first retains competing siblings
  -- across depths, always expanding the lightest pending state next.
  let priority := best.getNat != 0
  let iterations := if priority then budget.getNat else depth.getNat
  for _ in [:iterations] do
    let take := if priority then 1 else frontier.size
    let mut next := frontier.extract take frontier.size
    for node in frontier.extract 0 take do
      if node.path.size >= depth.getNat then continue
      for (t, parsed) in candidates do
        if trace.size >= budget.getNat || solution.isSome then break
        node.saved.restore true
        let beginNs ← IO.monoNanosNow
        let path := node.path.push t
        let mut status := "failed"
        let mut detail := ""
        match parsed with
        | .error _ => status := "unavailable"
        | .ok tac =>
          try
            withCurrHeartbeats <| withoutRecover <| evalTactic tac
            if !(← Core.getMessageLog).hasErrors then
              let gs ← getUnsolvedGoals
              if gs.isEmpty then
                let proofs ← roots.mapM fun g => instantiateMVars (mkMVar g)
                -- Suggestion tactics (especially apply?) may admit their goal.
                if proofs.any (fun e => e.hasSorry || e.hasMVar) then
                  status := "incomplete"
                  detail := "Unresolved or admitted term"
                else
                  status := "closed"
                  solution := some path
              else
                let remaining ← goalsText
                if seen.contains remaining then
                  status := "cycle"
                else
                  seen := seen.push remaining
                  status := "progress"
                  detail := remaining
                  if path.size < depth.getNat then
                    let penalty := if priority then path.size * 8 else 0
                    next := next.push ⟨← Tactic.saveState, path, gs.length * 100 + remaining.length + penalty⟩
          catch e =>
            detail := (← e.toMessageData.toString)
        trace := trace.push <| Json.mkObj [
          ("path", toJson path), ("status", toJson status),
          ("detail", toJson (detail.take 350).toString),
          ("us", toJson (((← IO.monoNanosNow) - beginNs) / 1000))]
      if solution.isSome || trace.size >= budget.getNat then break
    if solution.isSome || next.isEmpty || trace.size >= budget.getNat then break
    frontier := (next.qsort (fun a b => a.score < b.score)).extract 0 width.getNat
  if solution.isNone then start.restore true
  logInfo ("ATLAS_RESULT " ++ (Json.mkObj [
    ("goal", toJson initial), ("proof", toJson solution), ("trace", toJson trace)]).compress)

end ProofRosettaDraft
