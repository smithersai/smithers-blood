import Std

namespace Smithers.JournalCompaction

def retained (floor : Nat) (seqs : List Nat) : List Nat :=
  seqs.filter (fun seq => decide (floor ≤ seq))

def archived (floor : Nat) (seqs : List Nat) : List Nat :=
  seqs.filter (fun seq => decide (seq < floor))

theorem checkpoint_stays_in_replay (seqs : List Nat) (floor : Nat) (present : floor ∈ seqs) :
    floor ∈ retained floor seqs := by
  simp [retained, present]

theorem retired_events_have_receipts (seqs : List Nat) (floor seq : Nat) :
    seq ∈ archived floor seqs ↔ seq ∈ seqs ∧ seq < floor := by
  simp [archived]

theorem replay_contains_exactly_retained_events (seqs : List Nat) (floor seq : Nat) :
    seq ∈ retained floor seqs ↔ seq ∈ seqs ∧ floor ≤ seq := by
  simp [retained]

theorem archived_and_retained_are_disjoint (seqs : List Nat) (floor seq : Nat)
    (retired : seq ∈ archived floor seqs) : seq ∉ retained floor seqs := by
  rw [retired_events_have_receipts] at retired
  rw [replay_contains_exactly_retained_events]
  exact fun surviving => Nat.not_le_of_lt retired.2 surviving.2

def readerBehind (cursor : Int) (floor : Nat) : Prop := cursor < (floor : Int) - 1

theorem reader_rejection_iff_next_unread_is_retired (cursor : Int) (floor : Nat) :
    readerBehind cursor floor ↔ cursor + 1 < (floor : Int) := by
  unfold readerBehind
  omega

structure State where
  events : List Nat
  receipts : List Nat
  floor : Option Nat

/-- The partition in compact_in becomes visible only at successful COMMIT in compact_run. -/
def publish (state : State) (floor : Nat) (committed : Bool) : State :=
  if committed then
    { events := retained floor state.events
      receipts := state.receipts ++ archived floor state.events
      floor := some floor }
  else state

theorem failed_commit_preserves_replay_and_receipts (state : State) (floor : Nat) :
    publish state floor false = state := rfl

theorem committed_partition_preserves_sequence_identity (state : State) (floor seq : Nat) :
    seq ∈ (publish state floor true).events ∨ seq ∈ (publish state floor true).receipts ↔
    seq ∈ state.events ∨ seq ∈ state.receipts := by
  change seq ∈ retained floor state.events ∨ seq ∈ state.receipts ++ archived floor state.events ↔ _
  rw [replay_contains_exactly_retained_events, List.mem_append, retired_events_have_receipts]
  by_cases above : floor ≤ seq
  · simp [above, Nat.not_lt_of_ge above]
  · simp [above, Nat.lt_of_not_ge above, or_comm]

end Smithers.JournalCompaction
