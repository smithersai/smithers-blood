import Std
import Init.Omega

namespace Smithers.TimeTravelRootFork

def frameExists (frame : Nat) (lineage : String) (log : List (Nat × Option String)) : Prop :=
  frame = 0 ∨ (frame, none) ∈ log ∨ (frame, some lineage) ∈ log

theorem genesis_does_not_require_a_record (lineage : String) :
    frameExists 0 lineage [] := by
  exact Or.inl rfl

theorem positive_frame_rejects_a_sibling_record (frame : Nat) (lineage sibling : String)
    (positive : frame > 0) (different : lineage ≠ sibling) :
    ¬ frameExists frame lineage [(frame, some sibling)] := by
  simp [frameExists, Nat.ne_of_gt positive, different]

theorem positive_frame_can_address_untagged_legacy_history (frame : Nat) (lineage : String) :
    frameExists frame lineage [(frame, none)] := Or.inr (Or.inl (by simp))

structure Evidence where
  seq : Nat
  key : String × Nat
  finished : Bool

/-- Membership of the connection-local table stage_finished_attempts fills.
    The source's unique run sequence is supplied by SQLite. -/
def finishedBy (frame : Nat) (log : List Evidence) (identity : String × Nat) : Prop :=
  ∃ row ∈ log, row.seq ≤ frame ∧ row.key = identity ∧ row.finished = true

theorem a_started_attempt_is_not_authorized_by_its_start (frame seq : Nat) (identity : String × Nat) :
    ¬ finishedBy frame [⟨seq, identity, false⟩] identity := by
  simp [finishedBy]

theorem a_future_completion_is_not_authorized (frame seq : Nat) (identity : String × Nat)
    (future : frame < seq) :
    ¬ finishedBy frame [⟨seq, identity, true⟩] identity := by
  simp [finishedBy, Nat.not_le.mpr future]

theorem a_completion_at_the_cutover_is_authorized (frame : Nat) (identity : String × Nat) :
    finishedBy frame [⟨frame, identity, true⟩] identity := by
  simp [finishedBy]

theorem a_different_attempt_number_needs_its_own_evidence (frame : Nat) (key : String) (taken next : Nat)
    (different : taken ≠ next) :
    ¬ finishedBy frame [⟨frame, (key, taken), true⟩] (key, next) := by
  simp [finishedBy, different]

/-- The anti-join in require_resolved_crossings compares exact attempt
    identities. An irreversible crossing beyond the cut is outside history. -/
def unsafeAt (frame : Nat) (log : List Evidence) (boundary : Nat) (identity : String × Nat) : Prop :=
  boundary ≤ frame ∧ ¬ finishedBy frame log identity

theorem an_uncertain_irreversible_effect_blocks_publication (frame boundary : Nat)
    (log : List Evidence) (identity : String × Nat) (crossed : boundary ≤ frame)
    (unresolved : ¬ finishedBy frame log identity) : unsafeAt frame log boundary identity :=
  ⟨crossed, unresolved⟩

theorem a_finished_irreversible_effect_cannot_block_its_cut (frame boundary : Nat)
    (log : List Evidence) (identity : String × Nat) (settled : finishedBy frame log identity) :
    ¬ unsafeAt frame log boundary identity :=
  fun blocked => blocked.2 settled

theorem a_future_boundary_is_outside_the_fork (frame boundary : Nat) (log : List Evidence)
    (identity : String × Nat) (future : frame < boundary) : ¬ unsafeAt frame log boundary identity := by
  simp [unsafeAt, Nat.not_le.mpr future]

theorem marker_occupies_a_new_sequence (cut copied : Nat) (within : copied ≤ cut) : copied < cut + 1 := by
  omega

structure RunState (Value : Type) where
  payload : Value
  result : Option Value
  cancellation : Option Nat
  origins : List String

/-- The restartable projection uses origins from the current source, then
    removes terminal fields from the selected historical frame. -/
def restartable (parent : String) (current atFrame : RunState Value) (replacement : Option Value) :
    RunState Value :=
  ⟨replacement.getD atFrame.payload, none, none, parent :: current.origins⟩

theorem restart_clears_terminal_state (parent : String) (current historical : RunState Value)
    (rebinding : Option Value) :
    (restartable parent current historical rebinding).result = none ∧
      (restartable parent current historical rebinding).cancellation = none :=
  ⟨rfl, rfl⟩

theorem the_current_origin_chain_is_extended (parent : String) (current historical : RunState Value)
    (rebinding : Option Value) :
    (restartable parent current historical rebinding).origins = parent :: current.origins := rfl

theorem the_frame_payload_is_used_without_rebinding (parent : String)
    (current historical : RunState Value) :
    (restartable parent current historical none).payload = historical.payload := rfl

theorem an_explicit_null_can_replace_the_payload (parent : String)
    (current historical : RunState (Option Value)) :
    (restartable parent current historical (some none)).payload = none := rfl

/-- A named reservation is consumed only by its own parent and cut. -/
def matchingReservation (reservedParent requestedParent : String) (reservedSeq requestedSeq : Nat) : Prop :=
  reservedParent = requestedParent ∧ reservedSeq = requestedSeq

theorem another_frame_cannot_consume_an_intent (parent : String) (owned asked : Nat)
    (different : owned ≠ asked) : ¬ matchingReservation parent parent owned asked := by
  simp [matchingReservation, different]

theorem another_parent_cannot_consume_an_intent (owned asked : String) (seq : Nat)
    (different : owned ≠ asked) : ¬ matchingReservation owned asked seq seq := by
  simp [matchingReservation, different]

structure Published where
  source : List Nat
  reservation : Bool
  run : Bool
  journalCopied : Bool
  edge : Bool
  marker : Bool

/-- Models SQLite commit in create_root_fork. Failure before COMMIT closes the
    connection and rolls back every staged change. On success, all INSERTs and
    the reservation DELETE share the same transaction. -/
def publish (before : Published) (commit : Bool) : Published :=
  if commit then ⟨before.source, false, true, true, true, true⟩ else before

theorem publication_never_changes_source_rows (before : Published) (commit : Bool) :
    (publish before commit).source = before.source := by
  cases commit <;> rfl

theorem a_marker_failure_keeps_the_reservation_and_removes_staged_writes (before : Published) :
    publish before false = before := rfl

theorem a_successful_fork_has_a_prefix_marker_and_edge_instead_of_an_intent (before : Published) :
    publish before true = ⟨before.source, false, true, true, true, true⟩ := rfl

end Smithers.TimeTravelRootFork
