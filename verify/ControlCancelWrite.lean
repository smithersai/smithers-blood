import Std

namespace Smithers.ControlCancelWrite

structure DurableState where
  terminal : Bool
  requested : Option Nat
  actor : Option Nat
  deriving DecidableEq

/--
The writer serializes requests. `cancel_in` updates the request only once
while live. `request_control_cancel` commits the row revision and actor's
journal fact together, assuming SQLite's all-or-nothing transaction.
-/
def request (state : DurableState) (stamp actor : Nat) (committed : Bool) : DurableState :=
  if state.terminal || state.requested.isSome || !committed then state
  else {state with requested := some stamp, actor := some actor}

theorem first_request_records_both_halves (stamp actor : Nat) :
    request ⟨false, none, none⟩ stamp actor true = ⟨false, some stamp, some actor⟩ := rfl

theorem journal_failure_leaves_request_unwritten (stamp actor : Nat) :
    request ⟨false, none, none⟩ stamp actor false = ⟨false, none, none⟩ := rfl

theorem terminal_run_cannot_gain_a_request (prior existing : Option Nat) (stamp actor : Nat) (committed : Bool) :
    request ⟨true, prior, existing⟩ stamp actor committed = ⟨true, prior, existing⟩ := rfl

theorem already_requested_preserves_the_winner (first stamp actor : Nat) (existing : Option Nat) (committed : Bool) :
    request ⟨false, some first, existing⟩ stamp actor committed = ⟨false, some first, existing⟩ := rfl

theorem an_anonymous_request_at_zero_does_not_gain_an_actor (stamp actor : Nat) :
    request ⟨false, some 0, none⟩ stamp actor true = ⟨false, some 0, none⟩ := rfl

end Smithers.ControlCancelWrite
