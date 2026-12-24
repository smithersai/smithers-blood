import Std

namespace Smithers.EffectAssessment

inductive Classification where
  | blocking
  | warning
  | revertible
  deriving DecidableEq

inductive Route where
  | tierMismatch
  | incomplete
  | foreignDescriptor
  | missingKey
  | assessHandler
  deriving DecidableEq

/-- Native handler_route compares the exact kind's tier, status, descriptor, and idempotency evidence. -/
def route (tierMatch succeeded descriptorMatch keyAdmitted : Bool) : Route :=
  if !tierMatch then .tierMismatch
  else if !succeeded then .incomplete
  else if !descriptorMatch then .foreignDescriptor
  else if !keyAdmitted then .missingKey
  else .assessHandler

theorem foreign_tier_preempts_declared_handler (status descriptor key : Bool) :
    route false status descriptor key = .tierMismatch := rfl

theorem uncertain_completion_cannot_invoke_handler (descriptor key : Bool) :
    route true false descriptor key = .incomplete := rfl

theorem different_descriptor_cannot_invoke_handler (key : Bool) :
    route true true false key = .foreignDescriptor := rfl

theorem required_missing_key_is_refused :
    route true true true false = .missingKey := rfl

theorem all_checks_are_required_for_handler (tier status descriptor key : Bool) :
    route tier status descriptor key = .assessHandler ↔
      tier = true ∧ status = true ∧ descriptor = true ∧ key = true := by
  cases tier <;> cases status <;> cases descriptor <;> cases key <;> decide

/-- sealed_assessment must see a cache hit before classifying replay as a warning. -/
def sealed (hasKey hit : Bool) : Classification :=
  if hasKey && hit then .warning else .blocking

theorem missing_sealed_key_is_blocking (hit : Bool) :
    sealed false hit = .blocking := rfl

theorem missing_sealed_result_is_blocking (hasKey : Bool) :
    sealed hasKey false = .blocking := by
  simp [sealed]

/-- Compensable actions require a target change and, for repository restores, an operation. -/
def compensable (change whole operation : Bool) : Classification :=
  if change && (!whole || operation) then .revertible else .blocking

theorem no_change_blocks_workspace (whole operation : Bool) :
    compensable false whole operation = .blocking := rfl

theorem repository_restore_requires_operation (change : Bool) :
    compensable change true false = .blocking := by
  simp [compensable]

theorem workspace_can_use_only_a_change (operation : Bool) :
    compensable true false operation = .revertible := rfl

end Smithers.EffectAssessment
