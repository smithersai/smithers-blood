import Std

namespace Smithers.CodeModeValidation

inductive Handshake where
  | unset | ready | rejected | validated | unrecognized
  deriving DecidableEq

inductive Reply where
  | validated | compileFailed | protocolFailed
  deriving DecidableEq

/-- `compile_validation_status` pairs the pinned runner's first protocol line
    with its exit code. Any evidence of a tool call invalidates the result. -/
def result (protocol : Handshake) (successfulExit : Bool) (calls : Nat) : Reply :=
  if calls ≠ 0 then .protocolFailed else
  if successfulExit = true ∧ protocol = .validated then .validated else
  if successfulExit = false ∧ protocol = .rejected then .compileFailed else .protocolFailed

theorem exact_success_is_validated : result .validated true 0 = .validated := rfl

theorem compiler_rejection_is_typed : result .rejected false 0 = .compileFailed := rfl

theorem successful_exit_alone_is_insufficient : result .unset true 0 = .protocolFailed := rfl

theorem a_validation_header_cannot_override_a_failure : result .validated false 0 = .protocolFailed := rfl

theorem a_rejected_header_cannot_override_a_success : result .rejected true 0 = .protocolFailed := rfl

theorem ordinary_guest_ready_is_never_validation (success : Bool) (calls : Nat) :
    result .ready success calls = .protocolFailed := by simp [result]

theorem tool_activity_invalidates_any_compiler_result (protocol : Handshake) (success : Bool) (calls : Nat)
    (h : calls ≠ 0) : result protocol success calls = .protocolFailed := by simp [result, h]

theorem validated_result_requires_all_evidence (protocol : Handshake) (success : Bool) (calls : Nat)
    (h : result protocol success calls = .validated) : protocol = .validated ∧ success = true ∧ calls = 0 := by
  unfold result at h
  split at h
  · contradiction
  · rename_i zero
    split at h
    · rename_i matched
      exact ⟨matched.2, matched.1, Classical.not_not.mp zero⟩
    · split at h <;> contradiction

/-- The runner branches to its validated header and exits before the program
    launch statement when the host supplied `--validate`. -/
def launches (compileOnly compiled : Bool) : Bool := compiled && !compileOnly

theorem compiler_only_never_launches_a_program (compiled : Bool) : launches true compiled = false := by simp [launches]

theorem compilation_failure_never_launches_a_program (compileOnly : Bool) : launches compileOnly false = false := rfl

theorem ordinary_success_can_launch_the_program : launches false true = true := rfl

end Smithers.CodeModeValidation
