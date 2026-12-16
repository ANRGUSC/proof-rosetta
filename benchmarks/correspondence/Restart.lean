import Std
/- Independent finite model for Markov Proposition 5. p=7/15, D=2/5.
   rho=1/15, z=1/5. For spin y, multiply the inverse weight (1+5xy)/2
   then predict the next spin. Both coordinates carry the common scale 30^n.
   Keep even negative and zero masses when extending signed prefixes. -/
namespace Restart
abbrev State := Int × Int
def extend (s : State) (y : Int) : State :=
  (15 * (s.1 + 5*y*s.2), s.2 + 5*y*s.1)

def level : Nat → List State
  | 0 => [(1,0)]
  | n+1 => (level n).flatMap fun s => [extend s 1, extend s (-1)]

def maximum (i : Nat) (a b : Int) : Bool :=
  let xs := (level (i-1)).filter fun s => s.1 > 0
  xs.all (fun s => s.2.natAbs * b ≤ s.1 * a) &&
    xs.any (fun s => s.2.natAbs * b = s.1 * a)

-- The scalar update sends a/b to (5b-a)/(15(b-5a)).
set_option maxRecDepth 20000
set_option maxHeartbeats 4000000
theorem cannotRestart :
    maximum 2 1 3 = true ∧ (1:Nat)*5 > 3 ∧
    maximum 5 244 1425 = true ∧ (244:Nat)*5 < 1425 ∧
    maximum 6 6881 3075 = false ∧
    (5*1425-244:Nat)*3075 = 6881*15*(1425-5*244) := by decide
#print axioms cannotRestart
end Restart
