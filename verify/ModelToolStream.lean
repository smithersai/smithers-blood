import Std
import Init.Omega

namespace Smithers.ModelToolStream

inductive Shape where
  | empty | finiteObject | nonObject | invalid | nonfinite
  deriving DecidableEq

inductive Route where
  | complete | retain
  deriving DecidableEq

/-- Classification after JSON decoding and finite_arguments. Empty input is
    the provider's empty object. Invalid completion leaves the tool open. -/
def route (known : Bool) (shape : Shape) : Route :=
  if known = true ∧ (shape = .empty ∨ shape = .finiteObject) then .complete else .retain

theorem unknown_tools_do_not_complete (shape : Shape) :
    route false shape = .retain := by simp [route]

theorem a_live_tool_can_complete_only_with_an_object (known : Bool) (shape : Shape)
    (complete : route known shape = .complete) : known = true ∧ (shape = .empty ∨ shape = .finiteObject) := by
  unfold route at complete
  split at complete
  · assumption
  · contradiction

theorem a_nonfinite_nested_value_retains_the_open_call :
    route true .nonfinite = .retain := by decide

theorem an_invalid_candidate_retains_its_fragments :
    route true .invalid = .retain := by decide

def completedArguments (text : String) : String :=
  if text.isEmpty then "{}" else text

theorem closing_an_empty_live_tool_uses_an_empty_object : completedArguments "" = "{}" := rfl

/-- The interrupt route carries its evidence verbatim. No canonicalization
    occurs before the transcript records the partial tool argument string. -/
def interruptedArguments (text : String) : String := text

theorem an_interruption_never_invents_a_completed_argument (text : String) :
    interruptedArguments text = text := rfl

inductive Terminal where
  | normal | length | refusal
  deriving DecidableEq

/-- settle_anthropic takes malformed arguments through interrupt only for
    the provider's length and content-filter settlements. -/
def mayRetain (terminal : Terminal) : Bool :=
  terminal == .length || terminal == .refusal

theorem normal_settlement_cannot_turn_a_partial_argument_into_a_tool_result :
    mayRetain .normal = false := rfl

theorem truncated_settlements_record_partial_arguments :
    mayRetain .length = true ∧ mayRetain .refusal = true := by decide

theorem the_aggregate_fragment_debit_fits (retained added limit : Nat)
    (prior : retained ≤ limit) (accepted : added ≤ limit - retained) :
    retained + added ≤ limit := by omega

theorem the_normalized_response_debit_cannot_underflow (remaining emitted : Nat)
    (accepted : emitted ≤ remaining) : remaining - emitted + emitted = remaining := by omega

end Smithers.ModelToolStream
