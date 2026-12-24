import Std

namespace Smithers.AttemptAdmission

structure State where
  attempt : Option Nat
  startedEvent : Option Nat

/-- The guard before a fresh irreversible attempt in start_attempt. -/
def canStart (irreversible keyed : Bool) (attempt : Nat) : Bool :=
  !(irreversible && decide (attempt > 1) && !keyed)

theorem irreversible_retry_requires_idempotency_key (attempt : Nat) (retry : 1 < attempt) :
    canStart true false attempt = false := by
  simp [canStart, retry]

theorem first_irreversible_attempt_can_start : canStart true false 1 = true := rfl

/-- start_attempt publishes only after both guards and the journal insert succeed. -/
def publish (old : State) (stamp : Nat) (rowFence leaseFence permitted freshEvent committed : Bool) : State :=
  if rowFence && leaseFence && permitted && old.attempt.isNone && freshEvent && committed then
    { attempt := some stamp, startedEvent := some stamp }
  else old

theorem run_row_fence_is_required (old : State) (stamp : Nat) (lease permitted event committed : Bool) :
    publish old stamp false lease permitted event committed = old := by
  simp [publish]

theorem lease_fence_is_required (old : State) (stamp : Nat) (row permitted event committed : Bool) :
    publish old stamp row false permitted event committed = old := by
  simp [publish]

theorem journal_refusal_preserves_prior_state (old : State) (stamp : Nat) (row lease permitted commit : Bool) :
    publish old stamp row lease permitted false commit = old := by
  simp [publish]

theorem failed_commit_preserves_prior_state (old : State) (stamp : Nat) (row lease permitted event : Bool) :
    publish old stamp row lease permitted event false = old := by
  simp [publish]

theorem successful_admission_publishes_one_timestamp (stamp : Nat) (event : Option Nat) :
    publish { attempt := none, startedEvent := event } stamp true true true true true =
      { attempt := some stamp, startedEvent := some stamp } := rfl

theorem a_committed_attempt_cannot_be_started_twice (stamp retry : Nat) :
    let admitted : State := { attempt := some stamp, startedEvent := some stamp }
    publish admitted retry true true true true true = admitted := rfl

end Smithers.AttemptAdmission
