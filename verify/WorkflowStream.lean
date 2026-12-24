import Std

namespace Smithers.WorkflowStream

inductive Gate where
  | finish
  | drain
  | admit
  deriving DecidableEq

/-- The coordinator gate follows the drain of already-visible outcomes. -/
def gate (inFlight : Nat) (stopped complete : Bool) : Gate :=
  if stopped || complete then if inFlight = 0 then .finish else .drain
  else .admit

theorem stopped_work_never_admits (inFlight : Nat) (complete : Bool) :
    gate inFlight true complete ≠ .admit := by
  unfold gate
  simp
  split <;> decide

theorem stopped_work_waits_for_active_handlers (active : Nat) (complete : Bool) :
    gate (active + 1) true complete = .drain := by
  simp [gate]

theorem stopped_work_can_finish_when_every_handler_has_joined (complete : Bool) :
    gate 0 true complete = .finish := rfl

theorem success_can_open_the_next_permit_without_an_idle_pool (active : Nat) :
    gate (active + 1) false false = .admit := rfl

/--
There is at most one outbound ticket and one inbound result per active
admission. A worker has a ticket until it publishes a result. The
coordinator retires the permit only after handling that result.
-/
def accounted (cap tickets executing results : Nat) : Prop :=
  tickets + executing + results ≤ cap

theorem permit_bound_also_bounds_the_result_channel (cap tickets executing results : Nat)
    (valid : accounted cap tickets executing results) : results ≤ cap := by
  unfold accounted at valid
  omega

theorem taking_a_ticket_preserves_accounting (cap tickets executing results : Nat)
    (valid : accounted cap (tickets + 1) executing results) :
    accounted cap tickets (executing + 1) results := by
  unfold accounted at *
  omega

theorem delivering_a_result_preserves_accounting (cap tickets executing results : Nat)
    (valid : accounted cap tickets (executing + 1) results) :
    accounted cap tickets executing (results + 1) := by
  unfold accounted at *
  omega

theorem a_new_admission_requires_room (cap tickets executing results : Nat)
    (room : tickets + executing + results < cap) :
    accounted cap (tickets + 1) executing results := by
  unfold accounted
  omega

end Smithers.WorkflowStream
