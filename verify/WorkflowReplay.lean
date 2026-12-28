import Std

namespace Smithers.WorkflowReplay

inductive AttemptState where
  | running | succeeded | failed | suspended | unknown
  deriving DecidableEq

inductive Route where
  | replayValue | replayFailure | adopt | refuse
  deriving DecidableEq

/-- Models route_attempt over the state and columns read from one attempt row. -/
def route (state : AttemptState) (value error replayable : Bool) : Route :=
  if state = .succeeded ∧ value = true ∧ error = false then .replayValue
  else if state = .failed ∧ error = true ∧ value = false then .replayFailure
  else if state = .running ∧ value = false ∧ error = false ∧ replayable = true then .adopt
  else .refuse

theorem success_never_dispatches (repeatable : Bool) : route .succeeded true false repeatable = .replayValue := rfl

theorem failure_never_dispatches (repeatable : Bool) : route .failed false true repeatable = .replayFailure := rfl

theorem contradictory_terminal_evidence_refuses (repeatable : Bool) :
    route .succeeded true true repeatable = .refuse ∧ route .failed true true repeatable = .refuse := by
  constructor <;> rfl

theorem non_replayable_running_attempt_refuses (value error : Bool) :
    route .running value error false = .refuse := by
  simp [route]

theorem only_running_replayable_attempt_without_result_can_adopt
    (state : AttemptState) (value error repeatable : Bool) :
    route state value error repeatable = .adopt ↔
      state = .running ∧ value = false ∧ error = false ∧ repeatable = true := by
  cases state <;> cases value <;> cases error <;> cases repeatable <;> decide

/-- The adopter retains the original attempt number and only changes its owner. -/
structure Admission where
  number : Nat
  started : Nat
  owner : Nat

def rebind (old : Admission) (worker : Nat) (fenced receipt original committed : Bool) : Admission :=
  if fenced && receipt && original && committed && decide (old.owner ≠ worker) then
    { old with owner := worker }
  else old

theorem recovery_keeps_attempt_and_timestamp (old : Admission) (worker : Nat)
    (fenced receipt original committed : Bool) :
    (rebind old worker fenced receipt original committed).number = old.number ∧
      (rebind old worker fenced receipt original committed).started = old.started := by
  unfold rebind
  split <;> simp

theorem missing_start_receipt_prevents_adoption (old : Admission) (worker : Nat)
    (fenced original committed : Bool) :
    rebind old worker fenced false original committed = old := by
  simp [rebind]

theorem successful_rebind_makes_same_worker_ineligible (old : Admission) (worker : Nat)
    (different : old.owner ≠ worker) :
    let rebound := rebind old worker true true true true
    rebind rebound worker true true true true = rebound := by
  simp [rebind, different]

/-- Cancellation looks up only an absent, attempt-backed slot. System
    actions (including external waits) have no attempt to restore. -/
def restores (present system : Bool) (state : AttemptState) (value error repeatable : Bool) : Bool :=
  !present && !system && decide (route state value error repeatable = .replayValue)

theorem only_committed_values_are_restored (present system : Bool) (state : AttemptState)
    (value error repeatable : Bool) :
    restores present system state value error repeatable = true ↔
      present = false ∧ system = false ∧ state = .succeeded ∧ value = true ∧ error = false := by
  cases state <;> cases value <;> cases error <;> cases repeatable <;> simp [restores, route]

theorem live_output_is_not_duplicated (system : Bool) (state : AttemptState)
    (value error repeatable : Bool) :
    restores true system state value error repeatable = false := rfl

theorem cancellation_does_not_consume_a_wait (present : Bool) (state : AttemptState)
    (value error repeatable : Bool) :
    restores present true state value error repeatable = false := by
  simp [restores]

theorem nonrepeatable_success_is_recovered :
    restores false false .succeeded true false false = true := rfl

theorem cancellation_preserves_output_budget (budget used size : Nat)
    (within : used ≤ budget) (fits : size ≤ budget - used) :
    used + size ≤ budget ∧ budget - used - size = budget - (used + size) := by
  omega

end Smithers.WorkflowReplay
