import Std

namespace Smithers.AnthropicHttp

def quoteByte (byte : UInt8) : List UInt8 :=
  if byte = 34 ∨ byte = 92 then [92, byte] else [byte]

/-- The curl configuration body is on one quoted option line. Blood's JSON
    encoder supplies a single-line body. curl consumes the outer backslash. -/
def quoteBody (body : List UInt8) : List UInt8 := body.flatMap quoteByte

def unquoteBody : List UInt8 → List UInt8
  | [] => []
  | [92] => []
  | 92 :: byte :: rest => byte :: unquoteBody rest
  | byte :: rest => byte :: unquoteBody rest

theorem an_escaped_quote_is_not_an_option_delimiter : quoteByte 34 = [92, 34] := rfl

theorem an_escaped_backslash_has_a_second_layer : quoteByte 92 = [92, 92] := rfl

theorem quoted_body_decodes_to_exact_json (body : List UInt8) : unquoteBody (quoteBody body) = body := by
  induction body with
  | nil => rfl
  | cons byte tail prior =>
    by_cases slash : byte = 92
    · subst byte
      simpa [quoteBody, quoteByte, unquoteBody] using congrArg (List.cons 92) prior
    · by_cases quote : byte = 34
      · subst byte
        simpa [quoteBody, quoteByte, unquoteBody] using congrArg (List.cons 34) prior
      · simpa [quoteBody, quoteByte, slash, quote, unquoteBody] using congrArg (List.cons byte) prior

theorem quote_does_not_introduce_newline (body : List UInt8) (h : 10 ∉ body) : 10 ∉ quoteBody body := by
  simp [quoteBody, List.mem_flatMap]
  intro byte present
  by_cases special : byte = 34 ∨ byte = 92
  · rcases special with same | same <;> simp [same, quoteByte]
  · have notNewline : byte ≠ 10 := by intro same; exact h (same ▸ present)
    simp [quoteByte, special, Ne.symm notNewline]

structure Headers where
  read : Nat
  ready : Bool
  deriving DecidableEq

/-- `feed_provider_headers` bypasses every body byte after the final header
    delimiter and caps cumulative consumption even across interim responses. -/
def consume (ceiling : Nat) (s : Headers) (delimits : Bool) : Option Headers :=
  if s.ready then some s else
  if s.read = ceiling then none else some { read := s.read + 1, ready := delimits }

def feed (ceiling : Nat) : Headers → List Bool → Option Headers
  | state, [] => some state
  | state, finish :: tail => (consume ceiling state finish).bind (fun next => feed ceiling next tail)

theorem a_body_byte_cannot_change_headers (ceiling : Nat) (s : Headers) (delimits : Bool) (h : s.ready = true) :
    consume ceiling s delimits = some s := by simp [consume, h]

theorem an_entire_body_cannot_change_headers (ceiling : Nat) (s : Headers) (body : List Bool) (h : s.ready = true) :
    feed ceiling s body = some s := by
  induction body with
  | nil => rfl
  | cons _ _ step => simp [feed, consume, h, step]

theorem total_header_budget_refuses_excess (ceiling : Nat) (ready : Bool) :
    consume ceiling { read := ceiling, ready := false } ready = none := by simp [consume]

theorem header_budget_can_be_exact (ceiling : Nat) :
    consume (ceiling + 1) { read := ceiling, ready := false } true = some { read := ceiling + 1, ready := true } := by
  simp [consume]

theorem header_consumption_is_bounded (ceiling : Nat) (s after : Headers) (delimits : Bool)
    (within : s.read ≤ ceiling) (step : consume ceiling s delimits = some after) : after.read ≤ ceiling := by
  by_cases ready : s.ready = true
  · simp [consume, ready] at step
    exact step ▸ within
  · by_cases cap : s.read = ceiling
    · simp [consume, ready, cap] at step
    · simp [consume, ready, cap] at step
      rw [← step]
      simp
      omega

/-- The live collector feeds each event to `Transcript.accept` before sending
    that event through the same normalized encoder as the CLI stream. The
    comparison assumes encoded model events round trip through the decoder. -/
def delivered {E : Type} (roundTrip : E → E) (events : List E) : List E := events.map roundTrip

theorem live_collection_equals_delivered_transcript {E S : Type} (roundTrip : E → E) (accept : S → E → S)
    (state : S) (events : List E) (exactEvent : ∀ event, roundTrip event = event) :
    events.foldl accept state = (delivered roundTrip events).foldl accept state := by
  have exactMap : delivered roundTrip events = events := by
    induction events with
    | nil => rfl
    | cons event rest prior => simpa [delivered, exactEvent] using congrArg (List.cons event) prior
  rw [exactMap]

end Smithers.AnthropicHttp
