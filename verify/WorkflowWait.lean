import Std

namespace Smithers.WorkflowWait

inductive Route where
  | fenceLost
  | cancelRequested
  | resolve
  | park
  deriving DecidableEq

/-- The ownership, cancellation and completion routing in `wait_route`. -/
def route (held cancelled completed : Bool) : Route :=
  if !held then .fenceLost
  else if cancelled then .cancelRequested
  else if completed then .resolve
  else .park

theorem a_fenced_worker_can_neither_park_nor_consume (cancelled completed : Bool) :
    route false cancelled completed = .fenceLost := rfl

theorem cancellation_precedes_observation (completed : Bool) :
    route true true completed = .cancelRequested := rfl

theorem a_visible_completion_prevents_parking :
    route true false true = .resolve := rfl

theorem no_completion_parks_under_the_live_fence :
    route true false false = .park := rfl

structure WaitState where
  leaseHeld : Bool
  registered : Bool
  completion : Option Nat
  consumed : Bool
  deriving DecidableEq

/--
The atomic state updates in `await_event`. A failed SQLite transaction
retains its previous state, including the lease and completion.
-/
def enter (state : WaitState) (cancelled committed : Bool) : WaitState :=
  if !committed then state
  else match route state.leaseHeld cancelled state.completion.isSome with
    | .park => {state with leaseHeld := false, registered := true}
    | .resolve => {state with registered := false, consumed := true}
    | .fenceLost | .cancelRequested => state

/-- One accepted event delivery while the exact wait is visible. -/
def signal (state : WaitState) (value : Nat) : WaitState :=
  if state.registered then {state with completion := state.completion.or (some value)}
  else state

theorem rollback_keeps_the_lease_and_wait_state (state : WaitState) (cancelled : Bool) :
    enter state cancelled false = state := rfl

theorem successful_parking_releases_ownership_and_publishes_the_wait :
    enter ⟨true, false, none, false⟩ false true = ⟨false, true, none, false⟩ := rfl

theorem an_event_after_parking_is_durable_before_a_fresh_claim (value : Nat) :
    (signal (enter ⟨true, false, none, false⟩ false true) value).completion = some value := rfl

theorem an_event_before_another_drive_routes_to_resolution (value : Nat) :
    enter (signal ⟨true, true, none, false⟩ value) false true =
      ⟨true, false, some value, true⟩ := rfl

theorem consumed_value_remains_available_to_replay (value : Nat) (consumed : Bool) :
    enter ⟨true, false, some value, consumed⟩ false true = ⟨true, false, some value, true⟩ := rfl

theorem another_signal_after_consumption_cannot_replace_the_value (value other : Nat) :
    (signal (enter ⟨true, true, some value, false⟩ false true) other).completion = some value := rfl

end Smithers.WorkflowWait
