import Std

namespace Smithers.CodeModeBounds

/-- The subtraction check used by `room_for` before extending captured output. -/
def roomFor (cap used chunk : Nat) : Bool := decide (used ≤ cap ∧ chunk ≤ cap - used)

theorem admitted_iff_total_fits (cap used chunk : Nat) :
    roomFor cap used chunk = true ↔ used + chunk ≤ cap := by
  simp [roomFor]
  omega

theorem a_full_buffer_can_only_accept_empty (cap chunk : Nat) : roomFor cap cap chunk = true ↔ chunk = 0 := by
  simp [roomFor]

def append (cap used chunk : Nat) : Nat := if roomFor cap used chunk then used + chunk else used

theorem append_never_increases_beyond_cap (cap used chunk : Nat) (fits : used ≤ cap) :
    append cap used chunk ≤ cap := by
  by_cases allowed : roomFor cap used chunk = true
  · simpa [append, allowed] using (admitted_iff_total_fits cap used chunk).mp allowed
  · simpa [append, allowed] using fits

/-- Mirrors the saturating elapsed-time calculation in `remaining`. -/
def remaining (budget started now : Nat) : Nat := budget - (now - started)

theorem remaining_bounded (budget started now : Nat) : remaining budget started now ≤ budget := by
  unfold remaining
  omega

theorem elapsed_budget_refuses_more_io (budget started now : Nat) (expired : started + budget ≤ now) :
    remaining budget started now = 0 := by
  unfold remaining
  omega

end Smithers.CodeModeBounds
