-- Inserted after imports in the exporter and virtual query documents only.
namespace RosettaSemantic
open Lean Elab Tactic

private def binderKind (bi : BinderInfo) : String :=
  if bi.isInstImplicit then "tc" else if bi.isImplicit then "i"
  else if bi.isStrictImplicit then "s" else "e"

-- Prefix tree. An @n node has n+1 children (operator plus all arguments).
-- Bound variables retain de Bruijn indices. Binder names and source metadata
-- never enter the key. A large shared DAG must not expand without a bound.
private partial def encode (e : Expr) (acc : Array String := #[]) : Array String := Id.run do
  if acc.size > 2048 then return acc
  match e with
  | .mdata _ b => return encode b acc
  | .app .. =>
    let args := e.getAppArgs
    let mut a := encode e.getAppFn (acc.push ("@" ++ toString args.size))
    for x in args do
      a := encode x a
      if a.size > 2048 then break
    return a
  | .forallE _ t b bi => return encode b (encode t (acc.push ("∀" ++ binderKind bi)))
  | .lam _ t b bi => return encode b (encode t (acc.push ("λ" ++ binderKind bi)))
  | .letE _ t v b _ => return encode b (encode v (encode t (acc.push "let")))
  | .proj n i b => return encode b (acc.push ("." ++ n.toString ++ "." ++ toString i))
  | .const n _ => return acc.push (":" ++ n.toString)
  | .sort l => return acc.push (if l.isZero then "Prop" else "Sort")
  | .bvar i => return acc.push ("$" ++ toString i)
  | .fvar _ => return acc.push "$free"
  | .mvar _ => return acc.push "?"
  | .lit (.natVal n) => return acc.push ("#" ++ toString n)
  | .lit (.strVal s) => return acc.push ("str" ++ toString (hash s))

elab "rosetta_query " idx:num : tactic => withMainContext do
  let mut locals := #[]
  for decl in (← getLCtx) do
    if !decl.isImplementationDetail then locals := locals.push decl.toExpr
  let ty ← Meta.mkForallFVars locals (← instantiateMVars (← getMainTarget))
  let xs := encode ty
  logInfo ("ROSETTA_QUERY " ++ toString idx.getNat ++ " " ++ (toJson xs).compress)

end RosettaSemantic
