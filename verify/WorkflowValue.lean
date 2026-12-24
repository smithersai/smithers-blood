import Std

namespace Smithers.WorkflowValue

inductive ValueKind where
  | succeed | fail
  deriving DecidableEq

inductive Outcome where
  | value (json : String)
  | typedFailure (json : String)
  | refused
  deriving DecidableEq

/-- dispatch_value receives one resolved canonical JSON value. The error
    encoder constructs a Cause with a single Fail reason and that value. -/
def settle (kind : ValueKind) (json : String) (framedSize budget : Nat) : Outcome :=
  if framedSize > budget then .refused
  else match kind with
    | .succeed => .value json
    | .fail => .typedFailure json

theorem a_bounded_success_delivers_the_exact_value (json : String) (size limit : Nat)
    (valid : size ≤ limit) : settle .succeed json size limit = .value json := by
  simp [settle, Nat.not_lt_of_ge valid]

theorem a_bounded_failure_delivers_the_exact_error (json : String) (size limit : Nat)
    (valid : size ≤ limit) : settle .fail json size limit = .typedFailure json := by
  simp [settle, Nat.not_lt_of_ge valid]

theorem terminal_nodes_preserve_an_explicit_null (size limit : Nat) (valid : size ≤ limit) :
    settle .succeed "null" size limit = .value "null" ∧
    settle .fail "null" size limit = .typedFailure "null" := by
  exact ⟨a_bounded_success_delivers_the_exact_value _ _ _ valid,
    a_bounded_failure_delivers_the_exact_error _ _ _ valid⟩

theorem both_channels_refuse_an_oversized_frame (kind : ValueKind) (json : String) (size limit : Nat)
    (oversize : limit < size) : settle kind json size limit = .refused := by
  simp [settle, oversize]

theorem typed_failure_never_occupies_the_success_channel (json output : String) (size limit : Nat) :
    settle .fail json size limit ≠ .value output := by
  unfold settle
  split <;> simp

theorem success_never_occupies_the_failure_channel (json error : String) (size limit : Nat) :
    settle .succeed json size limit ≠ .typedFailure error := by
  unfold settle
  split <;> simp

/-- The early value dispatch in dispatch_one bypasses attempt admission for
    both kinds. Effectful action dispatch still uses the admission path. -/
def requiresAttempt (kind : Option ValueKind) : Bool :=
  kind.isNone

theorem pure_success_does_not_open_an_attempt : requiresAttempt (some .succeed) = false := rfl

theorem pure_failure_does_not_open_an_attempt : requiresAttempt (some .fail) = false := rfl

end Smithers.WorkflowValue
