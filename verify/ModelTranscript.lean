import Std

namespace Smithers.ModelTranscript

structure Fold (Metadata : Type) where
  settlement : Option Metadata
  parts : List String
  usage : Option Nat

/-- The first settlement after the most recent retry is authoritative.
    Transcript.accept keeps recording deltas and usage after settlement. -/
def settle (state : Fold Metadata) (value : Metadata) : Fold Metadata :=
  match state.settlement with
  | none => { state with settlement := some value }
  | some _ => state

def retry (_ : Fold Metadata) : Fold Metadata :=
  { settlement := none, parts := [], usage := none }

def usage (state : Fold Metadata) (counter : Option Nat) : Fold Metadata :=
  { state with usage := counter.or state.usage }

theorem the_first_settlement_wins (state : Fold Metadata) (first later : Metadata)
    (before : state.settlement = none) :
    (settle (settle state first) later).settlement = some first := by
  simp [settle, before]

theorem retry_discards_a_prior_message_and_usage (state : Fold Metadata) :
    (retry state).settlement = none ∧ (retry state).parts = [] ∧ (retry state).usage = none := by
  simp [retry]

theorem an_event_after_retry_can_settle_the_new_attempt (state : Fold Metadata) (value : Metadata) :
    (settle (retry state) value).settlement = some value := rfl

theorem a_missing_counter_preserves_the_previous_value (state : Fold Metadata) :
    (usage state none).usage = state.usage := rfl

theorem an_explicit_zero_counter_is_retained (state : Fold Metadata) :
    (usage state (some 0)).usage = some 0 := rfl

theorem late_usage_preserves_settlement (state : Fold Metadata) (counter : Nat) :
    (usage state (some counter)).settlement = state.settlement := rfl

inductive PartKind where
  | text | thinking | tool
  deriving DecidableEq

/-- append_part first uses the id index, then checks the part's fixed kind. -/
def delta (fixed incoming : PartKind) (old suffix : String) : String :=
  if fixed = incoming then old ++ suffix else old

theorem text_cannot_overwrite_tool_arguments (old suffix : String) :
    delta .tool .text old suffix = old := by simp [delta]

theorem matching_parts_accumulate_in_event_order (kind : PartKind) (old first later : String) :
    delta kind kind (delta kind kind old first) later = (old ++ first) ++ later := by simp [delta]

/-- ToolCallEnd repeats the complete argument text when present.
    Transcript projection retains protocol evidence even when it is incomplete. -/
def completeEvidence (seen : String) (replacement : Option String) : String :=
  replacement.getD seen

theorem a_missing_replacement_keeps_incomplete_history (seen : String) :
    completeEvidence seen none = seen := rfl

theorem an_explicit_replacement_supersedes_the_delta_text (seen replacement : String) :
    completeEvidence seen (some replacement) = replacement := rfl

end Smithers.ModelTranscript
