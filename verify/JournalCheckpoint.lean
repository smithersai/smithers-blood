import Std

namespace Smithers.JournalCheckpoint

def newer (seq : Nat) (floor : Option Nat) : Bool :=
  match floor with
  | none => true
  | some retained => decide (retained < seq)

inductive Admission where
  | fenceLost
  | missingEvent
  | compacted
  | admitted
  deriving DecidableEq

/-- The consensus guard in save_checkpoint precedes write_checkpoint_in. -/
def admit (fence event : Bool) (seq : Nat) (floor : Option Nat) : Admission :=
  if !fence then .fenceLost
  else if !event then .missingEvent
  else if !newer seq floor then .compacted
  else .admitted

theorem stale_owner_cannot_save_or_observe_target (event : Bool) (seq : Nat) (floor : Option Nat) :
    admit false event seq floor = .fenceLost := rfl

theorem missing_committed_event_precedes_compaction (seq : Nat) (floor : Option Nat) :
    admit true false seq floor = .missingEvent := rfl

theorem checkpoint_at_retained_floor_cannot_be_rewritten (seq : Nat) :
    admit true true seq (some seq) = .compacted := by
  simp [admit, newer]

theorem checkpoint_is_admitted_exactly_above_retained_floor (seq floor : Nat) :
    admit true true seq (some floor) = .admitted ↔ floor < seq := by
  simp [admit, newer]

theorem first_committed_event_can_checkpoint_without_floor :
    admit true true 0 none = .admitted := rfl

def publish (old : Option String) (state : String) (admission : Admission) (committed : Bool) : Option String :=
  if admission = .admitted ∧ committed then some state else old

theorem checkpoint_state_is_preserved_verbatim (old : Option String) (state : String) :
    publish old state .admitted true = some state := rfl

theorem checkpoint_failure_leaves_previous_state (old : Option String) (state : String) (admission : Admission) :
    publish old state admission false = old := by
  simp [publish]

end Smithers.JournalCheckpoint
