/- Included inside the existing statement-audit namespace. Leaves are typed references
   into the elaborated expression, never reparsed user text. -/
namespace RosettaScope

open Lean Meta

abbrev Table := Array (String × Expr)

def atom (e : Expr) (xs : Array Expr) (tab : Table) : MetaM (Json × Table) := do
  let label := toString (← ppExpr (e.instantiateRev xs))
  return (.arr #[.str "term", toJson tab.size, .str label], tab.push (label, e))

partial def write (e : Expr) (xs : Array Expr) (tab : Table) : MetaM (Json × Table) := do
  let e := e.consumeMData
  if let .forallE _ ty body _ := e then
    let (domain, tab) ← atom ty xs tab
    let type := ty.instantiateRev xs
    let isHyp ← isProp type
    let name := if isHyp then s!"h{xs.size}" else s!"x{xs.size}"
    return ← withLocalDeclD name.toName type fun x => do
      let (child, tab) ← write body (xs.push x) tab
      return (.arr #[.str (if isHyp then "Assume" else "For every"), .str name, domain, child], tab)
  if e.isAppOfArity ``Exists 2 then
    if let .lam _ ty body _ := e.appArg!.consumeMData then
      let (domain, tab) ← atom ty xs tab
      let (head, tab) ← atom e.appFn! xs tab
      let name := s!"x{xs.size}"
      return ← withLocalDeclD name.toName (ty.instantiateRev xs) fun x => do
        let (child, tab) ← write body (xs.push x) tab
        return (.arr #[.str "There exists", .str name, domain, head, child], tab)
  if let .letE _ ty v body _ := e then
    let (domain, tab) ← atom ty xs tab
    let (value, tab) ← atom v xs tab
    let name := s!"d{xs.size}"
    return ← withLetDecl name.toName (ty.instantiateRev xs) (v.instantiateRev xs) fun x => do
      let (child, tab) ← write body (xs.push x) tab
      return (.arr #[.str "Define", .str name, domain, value, child], tab)
  for (n, word) in [(``And, "Both"), (``Or, "At least one"), (``Iff, "If and only if")] do
    if e.isAppOfArity n 2 then
      let (left, tab) ← write e.appFn!.appArg! xs tab
      let (right, tab) ← write e.appArg! xs tab
      return (.arr #[.str word, left, right], tab)
  if e.isAppOfArity ``Not 1 then
    let (child, tab) ← write e.appArg! xs tab
    return (.arr #[.str "Not", child], tab)
  atom e xs tab

partial def read (tab : Table) (json : Json) : Except String Expr := do
  let row ← json.getArr?
  match row.toList with
  | [.str "term", key, .str label] =>
    let some (text, e) := tab[← key.getNat?]? | throw "missing term"
    unless text == label do throw "term label changed"
    return e
  | [.str "Not", child] => return mkApp (mkConst ``Not) (← read tab child)
  | [.str word, left, right] =>
    let op ← match word with
      | "Both" => pure ``And
      | "At least one" => pure ``Or
      | "If and only if" => pure ``Iff
      | _ => throw "unknown connective"
    return mkApp2 (mkConst op) (← read tab left) (← read tab right)
  | [.str word, .str n, domain, child] =>
    unless word == "For every" || word == "Assume" do throw "unknown binder"
    return .forallE n.toName (← read tab domain) (← read tab child) .default
  | [.str "There exists", .str n, domain, head, child] =>
    return mkApp (← read tab head) (.lam n.toName (← read tab domain) (← read tab child) .default)
  | [.str "Define", .str n, domain, value, child] =>
    return .letE n.toName (← read tab domain) (← read tab value) (← read tab child) false
  | _ => throw "invalid scope tree"

def check (e : Expr) : MetaM Json := do
  let (tree, table) ← write e #[] #[]
  let rebuilt ← ofExcept <| (Json.parse tree.compress).bind (read table)
  let env ← getEnv
  unless (Kernel.isDefEq env {} e rebuilt).toOption.getD false do throwError "scope reconstruction failed"
  return tree

end RosettaScope
