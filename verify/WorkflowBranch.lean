import Std

namespace Smithers.WorkflowBranch

/-- `chosen` evaluates only an output already settled by the dependency
graph. In the native runtime raw inputs and committed outputs are canonical
JSON before this comparison, so a replay observes the same value. -/
def selected (actual : Option Nat) (expected : Nat) (negate : Bool) : Bool :=
  match actual with
  | none => false
  | some value => (value == expected) != negate

theorem a_missing_subject_selects_neither_arm (expected : Nat) (negate : Bool) :
    selected none expected negate = false := rfl

theorem complementary_arms_are_exclusive (actual expected : Nat) :
    (selected (some actual) expected false && selected (some actual) expected true) = false := by
  simp [selected]

theorem complementary_arms_cover_a_produced_subject (actual expected : Nat) :
    (selected (some actual) expected false || selected (some actual) expected true) = true := by
  simp [selected]

def predecessorsAdmit (total available : Nat) (allowSkipped : Bool) : Bool :=
  if total == available then true else allowSkipped && decide (available > 0)

theorem skipped_inputs_propagate_by_default (total available : Nat) (missing : available < total) :
    predecessorsAdmit total available false = false := by
  have different : total ≠ available := by omega
  simp [predecessorsAdmit, different]

theorem a_join_with_no_selected_dependency_skips (total : Nat) (nonempty : total > 0) :
    predecessorsAdmit total 0 true = false := by
  have different : total ≠ 0 := by omega
  simp [predecessorsAdmit, different]

theorem a_join_with_a_selected_dependency_runs (total available : Nat) (selectedInput : 0 < available) :
    predecessorsAdmit total available true = true := by
  simp [predecessorsAdmit, selectedInput]

def attemptsAction (guard dependencies : Bool) : Bool := guard && dependencies

theorem unselected_arm_cannot_attempt_an_action (dependencies : Bool) :
    attemptsAction false dependencies = false := rfl

theorem missing_dependency_cannot_attempt_an_action (guard : Bool) :
    attemptsAction guard false = false := by
  simp [attemptsAction]

end Smithers.WorkflowBranch
