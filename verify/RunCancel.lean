import Std

namespace Smithers.RunCancel

inductive Status where
  | pending | suspended | running | completed | failed | cancelled
  deriving DecidableEq

def terminal : Status → Bool
  | .completed | .failed | .cancelled => true
  | _ => false

structure Row where
  status : Status
  requestedAt : Option Nat
  deriving DecidableEq

/-- The two predicates in `write_cancel`. The writer lock serializes callers. -/
def update (row : Row) (now : Nat) : Row :=
  if !terminal row.status && row.requestedAt.isNone then { row with requestedAt := some now } else row

theorem terminal_is_unchanged (settled : terminal row.status = true) (now : Nat) :
    update row now = row := by
  simp [update, settled]

theorem request_is_immutable (previous : row.requestedAt = some first) (now : Nat) :
    update row now = row := by
  simp [update, previous]

theorem status_is_unchanged (row : Row) (now : Nat) : (update row now).status = row.status := by
  unfold update
  split <;> rfl

theorem at_most_one_request (row : Row) (first second : Nat) :
    update (update row first) second = update row first := by
  by_cases done : terminal row.status = true
  · simp [update, done]
  · cases h : row.requestedAt <;> simp [update, done, h]

#print axioms terminal_is_unchanged
#print axioms request_is_immutable
#print axioms status_is_unchanged
#print axioms at_most_one_request

end Smithers.RunCancel
