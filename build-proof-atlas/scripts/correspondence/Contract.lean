/- Included verbatim after imports in the generated, replayable certificates. -/
namespace RosettaContract
set_option autoImplicit false

inductive Spec where
  | allN : (Nat → Spec) → Spec
  | someN : (Nat → Spec) → Spec
  | allZ : (Int → Spec) → Spec
  | someZ : (Int → Spec) → Spec
  | row : List Prop → Prop → Spec

def accepts (ps : List Prop) : Prop := ps.foldr And True
def applyAll (ps : List Prop) (p : Prop) : Prop := ps.foldr (fun h r => h → r) p

theorem curryRow (ps : List Prop) (p : Prop) :
    applyAll ps p ↔ (accepts ps → p) := by
  induction ps with
  | nil => exact ⟨fun hp _ => hp, fun h => h trivial⟩
  | cons a as ih =>
    change (a → applyAll as p) ↔ (a ∧ accepts as → p)
    exact ⟨fun f h => (ih.mp (f h.1)) h.2, fun f x => ih.mpr (fun y => f ⟨x, y⟩)⟩

def close : Spec → Prop
  | .allN f => ∀ n, close (f n)
  | .someN f => ∃ n, close (f n)
  | .allZ f => ∀ z, close (f z)
  | .someZ f => ∃ z, close (f z)
  | .row ps p => applyAll ps p

/-- Even existential choices are compared at *every* assignment, before closing. -/
def aligned : Spec → Spec → Prop
  | .allN f, .allN g => ∀ n, aligned (f n) (g n)
  | .someN f, .someN g => ∀ n, aligned (f n) (g n)
  | .allZ f, .allZ g => ∀ z, aligned (f z) (g z)
  | .someZ f, .someZ g => ∀ z, aligned (f z) (g z)
  | .row ps p, .row qs q => (accepts ps ↔ accepts qs) ∧ (p ↔ q)
  | _, _ => False

theorem sound {s t : Spec} (h : aligned s t) : close s ↔ close t := by
  induction s generalizing t with
  | allN f ih | allZ f ih =>
    cases t <;> try exact False.elim h
    exact forall_congr' (fun n => ih n (h n))
  | someN f ih | someZ f ih =>
    cases t <;> try exact False.elim h
    exact exists_congr (fun n => ih n (h n))
  | row ps p =>
    cases t <;> try exact False.elim h
    exact (curryRow ps p).trans ((imp_congr h.1 h.2).trans (curryRow _ _).symm)

-- A provable statement can lose admissible inputs while preserving truth.
example : ¬ aligned (.allN (fun x => .row [] (x = x)))
    (.allN (fun x => .row [0 < x] (x = x))) :=
  fun h => Nat.lt_irrefl 0 (((h 0).1.mp trivial).1)
#print axioms sound
end RosettaContract
