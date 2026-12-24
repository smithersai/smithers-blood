import Std

namespace Smithers.WorkflowLease

/-- `remaining_time` saturates elapsed time at the tolerance cutoff. -/
def remaining (confirmed now tolerance : Nat) : Nat :=
  tolerance - (now - confirmed)

/-- `pulse_budget` returns a reconfirmation flag and a process timeout. -/
def budget (confirmed now tolerance pulse normal : Nat) : Bool × Nat :=
  let left := remaining confirmed now tolerance
  if left = 0 then (true, pulse) else (false, min left normal)

theorem no_budget_at_or_after_cutoff (confirmed now tolerance : Nat) (expired : confirmed + tolerance ≤ now) :
    remaining confirmed now tolerance = 0 := by
  unfold remaining
  omega

theorem reservation_begins_at_cutoff (confirmed now tolerance pulse normal : Nat)
    (valid : 0 < tolerance) : (budget confirmed now tolerance pulse normal).1 = true ↔ confirmed + tolerance ≤ now := by
  by_cases expired : confirmed + tolerance ≤ now
  · simp [budget, no_budget_at_or_after_cutoff _ _ _ expired, expired]
  · have positive : 0 < remaining confirmed now tolerance := by
      unfold remaining
      omega
    simp [budget, Nat.ne_of_gt positive, expired]

theorem before_cutoff_uses_positive_capped_timeout (confirmed now tolerance pulse normal : Nat)
    (valid : 0 < tolerance) (available : now < confirmed + tolerance) (bounded : 0 < normal) :
    0 < (budget confirmed now tolerance pulse normal).2 ∧
      (budget confirmed now tolerance pulse normal).2 ≤ normal ∧
      now + (budget confirmed now tolerance pulse normal).2 ≤ confirmed + tolerance := by
  have positive : 0 < remaining confirmed now tolerance := by
    unfold remaining
    omega
  have room : now + remaining confirmed now tolerance ≤ confirmed + tolerance := by
    unfold remaining
    omega
  simp only [budget, Nat.ne_of_gt positive, ite_false]
  exact ⟨Nat.lt_min.mpr ⟨positive, bounded⟩, Nat.min_le_right _ _,
    Nat.le_trans (Nat.add_le_add_left (Nat.min_le_left _ _) now) room⟩

theorem reconfirm_uses_only_reserved_interval (confirmed now tolerance pulse normal : Nat)
    (expired : confirmed + tolerance ≤ now) : budget confirmed now tolerance pulse normal = (true, pulse) := by
  simp [budget, no_budget_at_or_after_cutoff _ _ _ expired]

def shouldPulse (stopping reconfirm : Bool) : Bool := !stopping || reconfirm

theorem completed_action_with_expired_lease_reconfirms (confirmed now tolerance pulse normal : Nat)
    (expired : confirmed + tolerance ≤ now) :
    shouldPulse true (budget confirmed now tolerance pulse normal).1 = true := by
  simp [shouldPulse, reconfirm_uses_only_reserved_interval _ _ _ _ _ expired]

/-- As implemented in `invoke_with_lease`, only a joined, normally stopped pulse permits the action result. -/
inductive PulseExit where
  | stopped | lost | failed

def permitsSettlement : PulseExit → Bool
  | .stopped => true
  | .lost | .failed => false

theorem lost_fence_refuses_settlement : permitsSettlement .lost = false := rfl

theorem failed_reconfirmation_refuses_settlement : permitsSettlement .failed = false := rfl

end Smithers.WorkflowLease
