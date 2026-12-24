import Std

namespace Smithers.RunOwnership

def maxSafe : Nat := 9007199254740991
def skew : Nat := 10000

/-- The guards in `lease_time_valid`, with natural subtraction justified by the branch. -/
def validTime (reading wall : Nat) : Prop :=
  reading ≤ maxSafe ∧ (reading ≤ wall ∨ reading - wall ≤ skew)

theorem validTime_iff (reading wall : Nat) :
    validTime reading wall ↔ reading ≤ maxSafe ∧ reading ≤ wall + skew := by
  unfold validTime
  omega

structure Mirror where
  lease : Nat
  row : Nat
  deriving DecidableEq

/-- The two `max` updates followed by the mirror and publication guards. -/
def renew (previous : Mirror) (reading : Nat) (ownerMatches claimAllows publication : Bool) : Mirror :=
  let lease := max previous.lease reading
  let row := max previous.row lease
  if ownerMatches && claimAllows && publication && decide (row = lease) then
    ⟨lease, row⟩
  else previous

theorem renew_monotone (previous : Mirror) (reading : Nat) (owner claim publication : Bool) :
    previous.lease ≤ (renew previous reading owner claim publication).lease ∧
    previous.row ≤ (renew previous reading owner claim publication).row := by
  simp only [renew]
  split
  · exact ⟨Nat.le_max_left _ _, Nat.le_max_left _ _⟩
  · exact ⟨Nat.le_refl _, Nat.le_refl _⟩

theorem renew_mirror_unchanged_on_failure (previous : Mirror) (reading : Nat) (owner claim : Bool) :
    renew previous reading owner claim false = previous := by
  simp [renew]

theorem renew_cannot_cross_owner_fence (previous : Mirror) (reading : Nat) (claim publication : Bool) :
    renew previous reading false claim publication = previous := by
  simp [renew]

theorem renewal_requires_available_claim (previous : Mirror) (reading : Nat) (owner publication : Bool) :
    renew previous reading owner false publication = previous := by
  simp [renew]

theorem mirrored_renewal_uses_one_stamp (previous : Mirror) (reading : Nat) (same : previous.row = previous.lease) :
    renew previous reading true true true = ⟨max previous.lease reading, max previous.lease reading⟩ := by
  simp [renew, same, Nat.max_eq_right (Nat.le_max_left previous.lease reading)]

/-- The owner predicate, request predicate and `COALESCE` in acknowledgement. -/
def acknowledge (previous : Option Nat) (now : Nat) (ownerMatches requested : Bool) : Option Nat :=
  if ownerMatches && requested then some (previous.getD now) else previous

theorem acknowledge_requires_request_and_owner (previous : Option Nat) (now : Nat) (owner requested : Bool)
    (refused : owner = false ∨ requested = false) :
    acknowledge previous now owner requested = previous := by
  rcases refused with h | h <;> simp [acknowledge, h]

theorem acknowledgement_keeps_first_receipt (first now : Nat) (owner requested : Bool) :
    acknowledge (some first) now owner requested = some first := by
  simp [acknowledge]

#print axioms validTime_iff
#print axioms renew_monotone
#print axioms renew_mirror_unchanged_on_failure
#print axioms renew_cannot_cross_owner_fence
#print axioms renewal_requires_available_claim
#print axioms mirrored_renewal_uses_one_stamp
#print axioms acknowledge_requires_request_and_owner
#print axioms acknowledgement_keeps_first_receipt

end Smithers.RunOwnership
