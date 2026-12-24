import Std

namespace Smithers.AnthropicRequest

/-- `anthropic_request_params` uses the established ceiling if it can fit both
    the thinking budget and the answer, otherwise it adds the answer reserve.
    This model covers finite integral positive token budgets with exact addition. -/
def tokenLimit (adaptive : Bool) (ceiling reserve : Nat) (stated budget : Option Nat) : Option Nat :=
  match budget with
  | none => some (stated.getD ceiling)
  | some n =>
    if adaptive then none else
    match stated with
    | some cap => if n < cap then some cap else none
    | none => some (if n < ceiling then ceiling else n + reserve)

theorem explicit_cap_retained_without_budget (adaptive : Bool) (ceiling reserve cap : Nat) :
    tokenLimit adaptive ceiling reserve (some cap) none = some cap := rfl

theorem absent_cap_defaults_to_ceiling (adaptive : Bool) (ceiling reserve : Nat) :
    tokenLimit adaptive ceiling reserve none none = some ceiling := rfl

theorem adaptive_refuses_manual_thinking (ceiling reserve budget : Nat) (stated : Option Nat) :
    tokenLimit true ceiling reserve stated (some budget) = none := rfl

theorem explicit_conflict_refused (ceiling reserve cap budget : Nat) (h : cap ≤ budget) :
    tokenLimit false ceiling reserve (some cap) (some budget) = none := by
  simp [tokenLimit, Nat.not_lt_of_ge h]

theorem accepted_thinking_leaves_answer_room (ceiling reserve budget cap : Nat) (stated : Option Nat)
    (room : 0 < reserve) (h : tokenLimit false ceiling reserve stated (some budget) = some cap) : budget < cap := by
  cases stated with
  | none =>
    by_cases fit : budget < ceiling
    · simp [tokenLimit, fit] at h
      omega
    · simp [tokenLimit, fit] at h
      omega
  | some stated =>
    by_cases fit : budget < stated
    · simp [tokenLimit, fit] at h
      omega
    · simp [tokenLimit, fit] at h

inductive Part where
  | text | thinking | redactedThinking | toolCall | toolResult
  deriving DecidableEq

def cacheable (p : Part) : Bool :=
  match p with | .thinking | .redactedThinking => false | _ => true

/-- `mark_message_breakpoint` scans the surviving stable prefix from the end.
    Empty/dropped messages already have no surviving wire blocks. -/
def mark (stable : Nat) (parts : List Part) : Option Part :=
  ((parts.take stable).reverse).find? cacheable

theorem empty_stable_prefix_marks_nothing (parts : List Part) : mark 0 parts = none := rfl

theorem mark_is_always_within_stable_prefix (stable : Nat) (parts : List Part) (p : Part)
    (h : mark stable parts = some p) : p ∈ parts.take stable := by
  have member := List.mem_of_find?_eq_some h
  simpa using member

theorem mark_never_targets_thinking (stable : Nat) (parts : List Part) (p : Part)
    (h : mark stable parts = some p) : p ≠ .thinking ∧ p ≠ .redactedThinking := by
  have valid := List.find?_some h
  constructor
  · intro same
    simp [same, cacheable] at valid
  · intro same
    simp [same, cacheable] at valid

theorem later_uncached_data_cannot_change_breakpoint (stable : Nat) (parts suffix : List Part)
    (h : stable ≤ parts.length) : mark stable (parts ++ suffix) = mark stable parts := by
  simp [mark, List.take_append_of_le_length h]

inductive Stop where | ordinary | length | filter | error | aborted
  deriving DecidableEq

/-- The assistant lowerer retains text and signed thinking independently of
    tool calls. A call is projected only if the assistant completed normally. -/
def lowerPart (stop : Stop) (part : Part) (nonempty signed : Bool) : Option Part :=
  if stop = .error ∨ stop = .aborted then none else
  match part with
  | .text => if nonempty then some .text else none
  | .thinking | .redactedThinking => if signed then some part else none
  | .toolCall => if stop = .length ∨ stop = .filter then none else some .toolCall
  | .toolResult => none

theorem aborted_turn_contributes_no_blocks (part : Part) (content signed : Bool) :
    lowerPart .aborted part content signed = none := by simp [lowerPart]

theorem failed_turn_contributes_no_blocks (part : Part) (content signed : Bool) :
    lowerPart .error part content signed = none := by simp [lowerPart]

theorem truncated_calls_do_not_reach_provider (nonempty signed : Bool) :
    lowerPart .length .toolCall nonempty signed = none ∧ lowerPart .filter .toolCall nonempty signed = none := by
  simp [lowerPart]

theorem unsigned_thinking_never_reaches_provider (stop : Stop) (nonempty : Bool) :
    lowerPart stop .thinking nonempty false = none ∧ lowerPart stop .redactedThinking nonempty false = none := by
  cases stop <;> simp [lowerPart]

theorem completed_signed_thinking_survives (nonempty : Bool) :
    lowerPart .ordinary .thinking nonempty true = some .thinking := rfl

/-- `anthropic_request_tools` selects declarations using the history's first
    activation, the immediate loader set, and the explicit model allowlist. -/
def deferTool (native lazy loader usedBeforeActivation : Bool) : Bool := native && lazy && !loader && !usedBeforeActivation

theorem portable_route_never_adds_native_deferral (lazy loader used : Bool) : deferTool false lazy loader used = false := rfl

theorem loaders_remain_immediate (native lazy used : Bool) : deferTool native lazy true used = false := by simp [deferTool]

theorem previously_used_tool_remains_immediate (native lazy loader : Bool) :
    deferTool native lazy loader true = false := by simp [deferTool]

theorem unactivated_lazy_tool_remains_deferred_when_supported : deferTool true true false false = true := rfl

end Smithers.AnthropicRequest
