import Std

namespace Smithers.IntegrationContract

/-- `make_error` removes complete trailing documentation suffixes. The
    counter abstracts the suffixes after matching against a UTF-8 string. A
    summary may include any earlier text, including trailing whitespace. -/
structure Document where
  summary : String
  suffixes : Nat
  deriving DecidableEq

def normalize (input : Document) : Document := ⟨input.summary, 0⟩

def render (input : Document) (includeDocs hasText : Bool) : Document :=
  ⟨(normalize input).summary, if includeDocs && hasText then 1 else 0⟩

theorem repeated_documentation_is_removed (input : Document) :
    (normalize input).suffixes = 0 := rfl

theorem rendered_document_round_trips_to_same_summary (input : Document) (includeDocs hasText : Bool) :
    normalize (render input includeDocs hasText) = normalize input := rfl

theorem empty_message_has_no_documentation (input : Document) (includeDocs : Bool) :
    (render input includeDocs false).suffixes = 0 := by simp [render]

/-- `require_segment` and `parse_signal` operate on segments after the
    colon-delimited scan. This model treats trim and nonempty verdicts as
    supplied by the UTF-8 scanner and verifies the structural part. -/
structure Segment where
  text : String
  normalized : Bool
  nonempty : Bool
  deriving DecidableEq

def admitted (segment : Segment) : Bool := segment.normalized && segment.nonempty

def parse (hasPrefix : Bool) : List Segment → Option (Segment × Segment)
  | [service, event] => if hasPrefix && admitted service && admitted event then some (service, event) else none
  | _ => none

theorem signal_parses_from_exactly_two_admitted_segments (service event : Segment)
    (serviceOk : admitted service = true) (eventOk : admitted event = true) :
    parse true [service, event] = some (service, event) := by simp [parse, serviceOk, eventOk]

theorem additional_delimiter_does_not_parse (hasPrefix : Bool) (service event extra : Segment) (rest : List Segment) :
    parse hasPrefix (service :: event :: extra :: rest) = none := rfl

theorem untrimmed_service_cannot_be_routed (hasPrefix : Bool) (service event : Segment)
    (untrimmed : service.normalized = false) :
    parse hasPrefix [service, event] = none := by simp [parse, admitted, untrimmed]

theorem empty_event_cannot_be_routed (hasPrefix : Bool) (service event : Segment)
    (empty : event.nonempty = false) : parse hasPrefix [service, event] = none := by simp [parse, admitted, empty]

/-- `durable_failure` carries the provider's classification or allows a
    step that reconciles a write to retry from its own durable evidence. -/
def retryable (providerRetry unknown reconciles : Bool) : Bool :=
  providerRetry || (reconciles && unknown)

def waitHint (providerRetry unknown reconciles : Bool) (wait : Option Nat) : Option Nat :=
  if retryable providerRetry unknown reconciles then wait.filter (· ≤ 9007199254740991) else none

theorem ambiguous_write_needs_reconciliation_without_provider_admission :
    retryable false true false = false := rfl

theorem reconciliation_admits_retry_for_ambiguous_write :
    retryable false true true = true := rfl

theorem ordinary_permanent_error_stays_permanent (reconciles : Bool) :
    retryable false false reconciles = false := by simp [retryable]

theorem permanent_failure_has_no_wait_hint (providerRetry unknown reconciles : Bool) (wait : Option Nat)
    (permanent : retryable providerRetry unknown reconciles = false) :
    waitHint providerRetry unknown reconciles wait = none := by simp [waitHint, permanent]

theorem zero_is_a_valid_wait_hint (providerRetry unknown reconciles : Bool)
    (retry : retryable providerRetry unknown reconciles = true) :
    waitHint providerRetry unknown reconciles (some 0) = some 0 := by simp [waitHint, retry]

def messageIds (ids : List Nat) : Option (List Nat) :=
  if !ids.isEmpty && ids.all (fun id => 0 < id && id ≤ 9007199254740991) then some ids else none

theorem admitted_message_ids_are_positive_safe_integers (ids : List Nat)
    (accepted : messageIds ids = some ids) (id : Nat) (member : id ∈ ids) :
    0 < id ∧ id ≤ 9007199254740991 := by
  unfold messageIds at accepted
  split at accepted
  · rename_i valid
    have all := (Bool.and_eq_true_iff.mp valid).2
    have ⟨low, high⟩ := Bool.and_eq_true_iff.mp (List.all_eq_true.mp all id member)
    exact ⟨of_decide_eq_true low, of_decide_eq_true high⟩
  · contradiction

end Smithers.IntegrationContract
