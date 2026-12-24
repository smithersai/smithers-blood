import Std

namespace Smithers.WorkflowParallel

/-- The restriction on parallel native handler invocations in `parallel_step`. -/
def permitted (replayable retries suspension : Bool) : Bool :=
  replayable && !retries && !suspension

theorem nonreplayable_steps_stay_serial (retries suspension : Bool) :
    permitted false retries suspension = false := rfl

theorem retrying_steps_stay_serial (replayable suspension : Bool) :
    permitted replayable true suspension = false := by
  simp [permitted]

theorem durable_suspension_stays_serial (replayable retries : Bool) :
    permitted replayable retries true = false := by
  simp [permitted]

theorem an_ordinary_replayable_step_can_join : permitted true false false = true := rfl

inductive Entry where
  | settled
  | fresh
  | adopted
  | failed
  deriving DecidableEq

/--
The parallel admission decisions in `inspect_parallel` and
`dispatch_parallel`, before any worker executes. The actual store supplies
the fence on each durable admission and the coordinator checks cancellation
before it launches the wave.
-/
def launches (entry : Entry) (fenced cancelled siblingFailed : Bool) : Bool :=
  fenced && !cancelled && !siblingFailed && (decide (entry = .fresh) || decide (entry = .adopted))

theorem a_settled_value_is_never_invoked_again (fenced cancelled siblingFailed : Bool) :
    launches .settled fenced cancelled siblingFailed = false := by
  simp [launches]

theorem a_settled_failure_is_never_invoked_again (fenced cancelled siblingFailed : Bool) :
    launches .failed fenced cancelled siblingFailed = false := by
  simp [launches]

theorem a_known_sibling_failure_prevents_starting_new_work (entry : Entry) (fenced cancelled : Bool) :
    launches entry fenced cancelled true = false := by
  simp [launches]

theorem a_lost_lease_prevents_launch (entry : Entry) (cancelled siblingFailed : Bool) :
    launches entry false cancelled siblingFailed = false := rfl

theorem cancellation_prevents_launch (entry : Entry) (fenced siblingFailed : Bool) :
    launches entry fenced true siblingFailed = false := by
  simp [launches]

theorem a_recovered_replayable_attempt_can_run_under_the_new_fence :
    launches .adopted true false false = true := rfl

/-- The coordinator checks the aggregate result cap even though jobs run independently. -/
def appendSize (cap used result : Nat) : Option Nat :=
  if used ≤ cap ∧ result ≤ cap - used then some (used + result) else none

theorem appended_result_respects_global_budget (cap used result total : Nat)
    (accepted : appendSize cap used result = some total) : total ≤ cap := by
  unfold appendSize at accepted
  split at accepted
  · simp_all
    omega
  · simp_all

end Smithers.WorkflowParallel
