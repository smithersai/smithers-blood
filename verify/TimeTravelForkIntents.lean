import Std
import Init.Omega

namespace Smithers.TimeTravelForkIntents

/-- mint_in reads the sum of two counts, then inserts one reservation in the
    same SQLite write transaction. Forgetting an intent leaves its row. -/
def ordinal (links intents : Nat) : Nat := links + intents + 1

theorem a_reservation_advances_the_next_ordinal (links intents : Nat) :
    ordinal links intents < ordinal links (intents + 1) := by
  simp [ordinal, Nat.add_assoc]

theorem moving_a_reservation_to_the_link_table_preserves_the_cursor (links intents : Nat) :
    ordinal links (intents + 1) = ordinal (links + 1) intents := by
  unfold ordinal
  omega

/-- abandon_at includes an old unclaimed intent only beyond its strict
    cutoff, and it keeps issuing claims until the row becomes forgotten. -/
def eligible (reserved cutoff : Nat) (reclaimed : Option Nat) (forgotten : Bool) : Prop :=
  forgotten = false ∧ (reclaimed.isSome = true ∨ reserved < cutoff)

theorem expiry_is_strict (now : Nat) : ¬ eligible now now none false := by
  simp [eligible]

theorem an_unacknowledged_claim_is_reissued_before_any_future_cutoff (reserved cutoff stamp : Nat) :
    eligible reserved cutoff (some stamp) false := ⟨rfl, Or.inl rfl⟩

theorem a_forgotten_intent_does_not_get_another_claim (reserved cutoff stamp : Nat) :
    ¬ eligible reserved cutoff (some stamp) true := by
  simp [eligible]

def claimStamp (now : Nat) (old : Option Nat) : Nat :=
  match old with
  | none => now
  | some previous => if previous ≥ now then previous + 1 else now

theorem a_first_claim_uses_wall_time (now : Nat) : claimStamp now none = now := rfl

theorem a_new_claim_strictly_advances_the_stamp (now previous : Nat) :
    previous < claimStamp now (some previous) := by
  simp only [claimStamp]
  split <;> omega

/-- forget_at's WHERE clause requires equality with the newest claim and
    still-unforgotten evidence. SQLite rejects overflow atomically. -/
def acknowledges (actual : Option Nat) (supplied : Nat) (forgotten : Bool) : Prop :=
  actual = some supplied ∧ forgotten = false

theorem a_previous_sweep_cannot_acknowledge_a_new_claim (now old : Nat) :
    ¬ acknowledges (some (claimStamp now (some old))) old false := by
  have newer := a_new_claim_strictly_advances_the_stamp now old
  have differs : claimStamp now (some old) ≠ old := by omega
  simp [acknowledges, differs]

theorem the_current_claim_can_be_acknowledged (stamp : Nat) :
    acknowledges (some stamp) stamp false := ⟨rfl, rfl⟩

theorem an_unclaimed_intent_cannot_be_forgotten (stamp : Nat) :
    ¬ acknowledges none stamp false := by
  simp [acknowledges]

end Smithers.TimeTravelForkIntents
