import Std

namespace Smithers.JournalMaintenance

/-- The bounded read of committed count and tail feeds maintenance_target. -/
def target (count threshold accepted : Nat) (tail floor : Option Nat) : Option Nat :=
  if threshold = 0 ∨ count < threshold then none
  else tail.filter (fun seq => decide (accepted ≤ seq) && (floor.map (fun prior => decide (prior < seq))).getD true)

theorem below_threshold_does_not_capture (count threshold accepted : Nat) (tail floor : Option Nat)
    (under : count < threshold) :
    target count threshold accepted tail floor = none := by
  simp [target, under]

theorem tail_must_include_the_trigger (count threshold accepted tail : Nat) (floor : Option Nat) (ahead : tail < accepted) :
    target count threshold accepted (some tail) floor = none := by
  simp [target, Nat.not_le.mpr ahead]

theorem retained_floor_cannot_be_the_capture (count threshold accepted floor : Nat) :
    target count threshold accepted (some floor) (some floor) = none := by
  simp [target]

structure JournalState where
  latest : Option Nat
  compacted : Option Nat
  live : List Nat

/-- checkpoint_and_compact performs both writes under the owner and reader gates.
    The old state already includes the event that triggered maintenance. -/
def publish (old : JournalState) (seq : Nat)
    (owner reader captured written compacted committed : Bool) : JournalState :=
  if owner && reader && captured && written && compacted && committed then
    ⟨some seq, some seq, old.live.filter (seq ≤ ·)⟩
  else old

theorem lost_owner_cannot_publish_capture (old : JournalState) (seq : Nat) (reader captured written compacted committed : Bool) :
    publish old seq false reader captured written compacted committed = old := by
  simp [publish]

theorem live_reader_preserves_the_old_state (old : JournalState) (seq : Nat) (owner captured written compacted committed : Bool) :
    publish old seq owner false captured written compacted committed = old := by
  simp [publish]

theorem compaction_failure_rolls_back_the_checkpoint (old : JournalState) (seq : Nat) (owner reader captured written committed : Bool) :
    publish old seq owner reader captured written false committed = old := by
  simp [publish]

theorem failure_keeps_the_trigger_event (old : JournalState) (seq event : Nat) (owner reader captured written compacted : Bool)
    (present : event ∈ old.live) :
    event ∈ (publish old seq owner reader captured written compacted false).live := by
  simpa [publish] using present

theorem successful_publication_pairs_checkpoint_and_floor (old : JournalState) (seq : Nat) :
    (publish old seq true true true true true true).latest = (publish old seq true true true true true true).compacted := rfl

theorem compaction_retains_its_checkpoint_event (old : JournalState) (seq : Nat) (present : seq ∈ old.live) :
    seq ∈ (publish old seq true true true true true true).live := by
  simpa [publish] using present

end Smithers.JournalMaintenance
