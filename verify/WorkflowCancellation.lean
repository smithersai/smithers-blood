import Std

namespace Smithers.WorkflowCancellation

inductive Admission where
  | allowed | cancelled | fenced
  deriving DecidableEq

/-- `settle_attempt` gates settlement under the SQLite write lock after both fences. -/
def admit (owner attemptOwner guarded : Bool) (requestAt : Option Nat) : Admission :=
  if !(owner && attemptOwner) then .fenced
  else if guarded && requestAt.isSome then .cancelled
  else .allowed

theorem lost_owner_always_fences (attempt guarded : Bool) (request : Option Nat) :
    admit false attempt guarded request = .fenced := rfl

theorem observed_request_wins_guarded_settlement (atMs : Nat) :
    admit true true true (some atMs) = .cancelled := rfl

theorem observation_includes_time_zero : admit true true true (some 0) = .cancelled := rfl

theorem unguarded_settlement_preserves_previous_admission (request : Option Nat) :
    admit true true false request = .allowed := rfl

/-- Models `coalesce` in `write_acknowledgement`, including repeat pulses. -/
def remember (previous : Option Nat) (current : Nat) : Option Nat :=
  some (previous.getD current)

theorem remembers_first_receipt (first later : Nat) : remember (some first) later = some first := rfl

theorem repeats_do_not_replace_receipt (first later : Nat) :
    remember (remember none first) later = some first := rfl

/-- The cancellation terminal transition writes its acknowledgement and status together. -/
def finish (ack : Option Nat) (now : Nat) (owned requested committed : Bool) : Bool × Option Nat :=
  if owned && requested && committed then (true, remember ack now) else (false, ack)

theorem terminal_refusal_keeps_ack (ack : Option Nat) (time : Nat) (owned requested : Bool) :
    finish ack time owned requested false = (false, ack) := by simp [finish]

theorem terminal_cancel_contains_ack (ack : Option Nat) (time : Nat) :
    (finish ack time true true true).2.isSome = true := rfl

end Smithers.WorkflowCancellation
