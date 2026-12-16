/- Closed source language. An external parser may *propose* syntax. Lean checks its
   canonical text and independently computes its denotation, including bound slots. -/
namespace RosettaContract.Controlled
set_option autoImplicit false

inductive AOp where | plus | minus | times | div | rem
inductive Cmp where | eq | ne | le | lt | ge | gt
inductive Conn where | conj | disj | impl | iff
inductive NumTerm where
  | index (i : Nat)
  | lit (n : Nat)
  | neg (a : NumTerm)
  | power (a : NumTerm) (k : Nat)
  | bin (op : AOp) (a b : NumTerm)
inductive Formula where
  | truth (b : Bool)
  | cmp (op : Cmp) (a b : NumTerm)
  | neg (a : Formula)
  | binary (op : Conn) (a b : Formula)
structure Document where
  signed : Bool
  binders : List (Bool × String) -- true for existential
  inputs : List Formula
  output : Formula

def binaryText (a op b : String) := "(" ++ a ++ " " ++ op ++ " " ++ b ++ ")"

def NumTerm.text (xs : List String) : NumTerm → String
  | .index i => xs.getD i "?"
  | .lit n => toString n
  | .neg a => "(negative " ++ a.text xs ++ ")"
  | .power a k => binaryText (a.text xs) "to the power" (toString k)
  | .bin op a b =>
    binaryText (a.text xs) (match op with
      | .plus => "plus" | .minus => "minus" | .times => "times"
      | .div => "divided by" | .rem => "modulo") (b.text xs)

def Formula.text (xs : List String) : Formula → String
  | .truth b => if b then "True" else "False"
  | .neg a => "(not " ++ a.text xs ++ ")"
  | .cmp op a b => binaryText (a.text xs) (match op with
    | .eq => "equals" | .ne => "differs from" | .le => "is at most"
    | .lt => "is less than" | .ge => "is at least" | .gt => "is greater than") (b.text xs)
  | .binary op a b => binaryText (a.text xs) (match op with
    | .conj => "and" | .disj => "or" | .impl => "implies" | .iff => "if and only if") (b.text xs)

def Document.text (d : Document) : String :=
  let xs := d.binders.map Prod.snd
  let decls := d.binders.map fun (ex, x) =>
    (if ex then (if d.signed then "There exists an " else "There exists a ") else "For every ") ++
    (if d.signed then "integer " else "natural number ") ++ x ++ ".\n"
  String.join decls ++ String.join (d.inputs.map fun p => "Assume " ++ p.text xs ++ ".\n") ++
    "Then " ++ d.output.text xs ++ "."

def NumTerm.valid (z : Bool) (size : Nat) : NumTerm → Bool
  | .index i => i < size
  | .lit _ => true
  | .neg a => z && a.valid z size
  | .power a k => k ≤ 128 && a.valid z size
  | .bin _ a b => a.valid z size && b.valid z size

def Formula.valid (z : Bool) (size : Nat) : Formula → Bool
  | .truth _ => true
  | .neg a => a.valid z size
  | .cmp _ a b => a.valid z size && b.valid z size
  | .binary _ a b => a.valid z size && b.valid z size

def labelOK (x : String) : Bool :=
  match x.toList with
  | a :: rest => a.isAlpha && rest.all Char.isDigit
  | [] => false

def Document.valid (d : Document) : Bool :=
  let xs := d.binders.map Prod.snd
  xs.all labelOK && decide xs.Nodup &&
    (d.inputs ++ [d.output]).all (Formula.valid d.signed xs.length)

def NumTerm.value {α : Type} [NatCast α] [Add α] [Sub α] [Mul α] [Div α] [Mod α] [Pow α Nat]
    (negate : α → α) (xs : List α) : NumTerm → α
  | .index i => xs.getD i (Nat.cast 0)
  | .lit n => Nat.cast n
  | .neg a => negate (a.value negate xs)
  | .power a k => (a.value negate xs)^k
  | .bin op a b =>
    let u := a.value negate xs
    let v := b.value negate xs
    match op with
    | .plus => u + v | .minus => u - v | .times => u * v
    | .div => u / v | .rem => u % v

def Formula.value {α : Type} [LE α] [LT α] (f : NumTerm → α) : Formula → Prop
  | .truth b => if b then True else False
  | .neg a => ¬ a.value f
  | .cmp op a b =>
    match op with
    | .eq => f a = f b | .ne => f a ≠ f b | .le => f a ≤ f b
    | .lt => f a < f b | .ge => f a ≥ f b | .gt => f a > f b
  | .binary op a b =>
    match op with
    | .conj => a.value f ∧ b.value f | .disj => a.value f ∨ b.value f
    | .impl => a.value f → b.value f | .iff => a.value f ↔ b.value f

def nest {α : Type} (allQ exQ : (α → Spec) → Spec) (row : List α → Spec)
    (xs : List α) : List (Bool × String) → Spec
  | [] => row xs
  | (ex,_) :: rest => (if ex then exQ else allQ)
      (fun x => nest allQ exQ row (xs ++ [x]) rest)

def Document.meaning (d : Document) : Spec :=
  if d.signed then
    nest .allZ .someZ (fun xs =>
      let f := Formula.value (NumTerm.value Neg.neg xs)
      .row (d.inputs.map f) (f d.output)) [] d.binders
  else
    nest .allN .someN (fun xs =>
      let f := Formula.value (NumTerm.value id xs)
      .row (d.inputs.map f) (f d.output)) [] d.binders

def denotes (s : String) (p : Spec) : Prop :=
  ∃ d : Document, d.valid = true ∧ d.text = s ∧ d.meaning = p

end RosettaContract.Controlled
