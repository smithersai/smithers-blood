import Std

namespace Smithers.WorkflowCatch

inductive Reason where
  | failure (error : Nat)
  | interrupt
  | defect
  | invalid
  deriving DecidableEq

/-- The cause scan in catch_input records the first Fail and refuses the
    entire cause when a defect or a malformed reason appears. -/
def firstTyped (first : Option Nat) : List Reason → Option Nat
  | [] => first
  | .failure value :: rest => firstTyped (first.or (some value)) rest
  | .interrupt :: rest => firstTyped first rest
  | .defect :: _ | .invalid :: _ => none

theorem second_failure_cannot_replace_first (first second : Nat) :
    firstTyped none [.failure first, .failure second] = some first := rfl

theorem interrupt_preserves_first_failure (before after : List Reason) (seen : Option Nat) :
    firstTyped seen (before ++ .interrupt :: after) = firstTyped seen (before ++ after) := by
  induction before generalizing seen with
  | nil => rfl
  | cons reason rest ih =>
      cases reason <;> simp [firstTyped, ih]

theorem later_defect_vetoes_earlier_typed_failure (first : Nat) :
    firstTyped none [.failure first, .defect] = none := rfl

theorem malformed_later_reason_vetoes_earlier_failure (first : Nat) :
    firstTyped none [.failure first, .invalid] = none := rfl

inductive Status where
  | completed | failed | cancelled | parked
  deriving DecidableEq

def recover (status : Status) (reasons : List Reason) (accepts reserved : Nat → Bool) : Option Nat :=
  if status = .failed then
    (firstTyped none reasons).filter (fun value => accepts value && !reserved value)
  else none

theorem cancelled_never_selects_handler (reasons : List Reason) (accepts reserved : Nat → Bool) :
    recover .cancelled reasons accepts reserved = none := rfl

theorem suspended_never_selects_handler (reasons : List Reason) (accepts reserved : Nat → Bool) :
    recover .parked reasons accepts reserved = none := rfl

theorem success_passes_without_handler (reasons : List Reason) (accepts reserved : Nat → Bool) :
    recover .completed reasons accepts reserved = none := rfl

theorem reserved_failure_never_selects_handler (error : Nat) (accepts reserved : Nat → Bool)
    (denied : reserved error = true) :
    recover .failed [.failure error] accepts reserved = none := by
  simp [recover, firstTyped, denied]

theorem filter_mismatch_never_selects_handler (error : Nat) (accepts reserved : Nat → Bool)
    (denied : accepts error = false) :
    recover .failed [.failure error] accepts reserved = none := by
  simp [recover, firstTyped, denied]

theorem handler_input_is_the_selected_error (error : Nat) (accepts reserved : Nat → Bool)
    (allowed : accepts error = true) (ordinary : reserved error = false) :
    recover .failed [.failure error] accepts reserved = some error := by
  simp [recover, firstTyped, allowed, ordinary]

end Smithers.WorkflowCatch
