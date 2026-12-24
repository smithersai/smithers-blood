import Std

namespace Smithers.JournalFollow

/-- Corresponds to follow_sequence and the strict SQLite selection bound.
    The read service validates that persisted sequences fit the native range. -/
def advance (after : Option Nat) (seq : Nat) : Option Nat :=
  match after with
  | none => some seq
  | some last => if last < seq then some seq else none

def cursor (after : Option Nat) : Int :=
  match after with
  | none => -1
  | some seq => seq

theorem advance_iff_exclusive (after : Option Nat) (seq : Nat) :
    advance after seq = some seq ↔ cursor after < (seq : Int) := by
  cases after with
  | none =>
    simp [advance, cursor]
    omega
  | some last =>
    by_cases newer : last < seq
    · simp [advance, cursor, newer]
    · simp [advance, cursor, newer]

theorem rejected_sequence_cannot_advance (last seq : Nat) (stale : seq ≤ last) :
    advance (some last) seq = none := by
  simp [advance, Nat.not_lt.mpr stale]

/-- Corresponds to follow_page updating its cursor after the output write. -/
def afterWrite (after : Option Nat) (seq : Nat) (written : Bool) : Option Nat :=
  if written then (advance after seq).or after else after

theorem failed_write_preserves_checkpoint (after : Option Nat) (seq : Nat) :
    afterWrite after seq false = after := rfl

theorem written_entry_excluded_on_reconnect (after : Option Nat) (seq : Nat)
    (newer : cursor after < (seq : Int)) : advance (afterWrite after seq true) seq = none := by
  have admitted := (advance_iff_exclusive after seq).mpr newer
  have written : afterWrite after seq true = some seq := by
    simp [afterWrite, admitted]
  rw [written]
  exact rejected_sequence_cannot_advance seq seq (Nat.le_refl seq)

theorem next_higher_entry_available_on_reconnect (after : Option Nat) (seq next : Nat)
    (newer : cursor after < (seq : Int)) (greater : seq < next) :
    advance (afterWrite after seq true) next = some next := by
  have admitted := (advance_iff_exclusive after seq).mpr newer
  have written : afterWrite after seq true = some seq := by
    simp [afterWrite, admitted]
  rw [written]
  simp [advance, greater]

/-- A PageLimit failure occurs before the output loop. The retry halves the
    requested page size until the journal can supply a page or a typed error. -/
theorem reduce_page_budget_terminates (limit : Nat) (reducible : 1 < limit) :
    1 ≤ limit / 2 ∧ limit / 2 < limit := by
  omega

end Smithers.JournalFollow
