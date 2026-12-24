import Std

namespace Smithers.SnapshotProjection

/-- `step_projection` indexes its previous state by the lineage stamped on
    the journal event. The decoder supplies typed snapshot and plan facts. -/
structure Lineage where
  pointer : Option Nat := none
  operation : Option Nat := none
  plan : Option Nat := none
  deriving DecidableEq

def notePlan (previous : Lineage) (digest : Option Nat) : Lineage :=
  match digest with
  | none => previous
  | some value => { previous with plan := some value }

def noteSnapshot (previous : Lineage) (pointer operation : Option Nat) : Lineage :=
  match pointer with
  | none => previous
  | some value => { previous with pointer := some value, operation }

def update (state : Nat → Lineage) (lineage : Nat) (step : Lineage → Lineage) : Nat → Lineage :=
  fun id => if id = lineage then step (state id) else state id

def anchor (state : Lineage) : Option (Nat × Option Nat × Option Nat) :=
  state.pointer.map fun pointer => (pointer, state.operation, state.plan)

theorem digest_absence_preserves_effective_plan (previous : Lineage) :
    notePlan previous none = previous := rfl

theorem plan_projection_does_not_change_workspace_identity (previous : Lineage) (digest : Option Nat) :
    (notePlan previous digest).pointer = previous.pointer ∧ (notePlan previous digest).operation = previous.operation := by
  cases digest <;> exact ⟨rfl, rfl⟩

theorem capturing_a_new_pointer_without_operation_clears_the_old_operation (previous : Lineage) (next : Nat) :
    (noteSnapshot previous (some next) none).operation = none := rfl

theorem capturing_a_new_pointer_preserves_the_plan (previous : Lineage) (next : Nat) (operation : Option Nat) :
    (noteSnapshot previous (some next) operation).plan = previous.plan := rfl

theorem carried_snapshot_keeps_the_lineages_matching_operation (previous : Lineage) (supplied : Option Nat) :
    noteSnapshot previous none supplied = previous := rfl

theorem unknown_lineage_cannot_invent_a_pointer (supplied : Option Nat) :
    anchor (noteSnapshot {} none supplied) = none := rfl

theorem adding_evidence_never_changes_another_lineage (state : Nat → Lineage) (owner reader : Nat)
    (step : Lineage → Lineage) (different : reader ≠ owner) :
    update state owner step reader = state reader := by simp [update, different]

theorem another_lineage_cannot_supply_a_carried_snapshot (state : Nat → Lineage) (owner reader pointer : Nat)
    (different : reader ≠ owner) (noPointer : (state reader).pointer = none) :
    anchor (update state owner (fun prior => noteSnapshot prior (some pointer) none) reader) = none := by
  simp [update, different, anchor, noPointer]

/-- `scan_projection` requests only entries above the anchored cursor and
    stops at the inclusive upper bound. Journal sequences are safe integers
    checked by the native journal reader. -/
def eligible (lower : Option Nat) (upper seq : Nat) : Bool :=
  (match lower with | none => true | some floor => decide (floor < seq)) && decide (seq ≤ upper)

theorem anchored_history_is_not_scanned_again (floor bound seq : Nat) (already : seq ≤ floor) :
    eligible (some floor) bound seq = false := by simp [eligible, Nat.not_lt.mpr already]

theorem frame_cutoff_is_inclusive (floor bound : Nat) (later : floor < bound) :
    eligible (some floor) bound bound = true := by simp [eligible, later]

theorem later_frames_do_not_become_anchors (lower : Option Nat) (bound seq : Nat) (past : bound < seq) :
    eligible lower bound seq = false := by simp [eligible, Nat.not_le.mpr past]

/-- `refresh_projection` uses a single SQLite write transaction for reads
    and all output pages. SQLite serializes its writers and discards an
    uncommitted transaction when the connection closes. -/
def finish (committed : Bool) (before pages : List Nat) : List Nat :=
  if committed then before ++ pages else before

theorem failed_projection_does_not_publish_an_earlier_page (before pages : List Nat) :
    finish false before pages = before := rfl

theorem successful_projection_publishes_all_staged_pages (before pages : List Nat) :
    finish true before pages = before ++ pages := rfl

/-- `same_workspace_evidence` compares the generation and full anchor re-read
    in the fork publication transaction against the preflight observation.
    Anchor identity includes the run, lineage, frame, pointer, operation and
    plan digest. -/
structure AnchorIdentity where
  run : Nat
  lineage : Nat
  seq : Nat
  pointer : Nat
  operation : Option Nat
  plan : Option Nat
  deriving DecidableEq

structure ForkEvidence where
  generation : Nat
  anchor : Option AnchorIdentity
  deriving DecidableEq

def canPublish (before current : ForkEvidence) : Bool :=
  decide (before.generation = current.generation) && decide (before.anchor = current.anchor)

theorem unchanged_fork_anchor_can_publish (before : ForkEvidence) :
    canPublish before before = true := by simp [canPublish]

theorem fork_cannot_publish_in_a_different_generation (before current : ForkEvidence)
    (changed : before.generation ≠ current.generation) :
    canPublish before current = false := by simp [canPublish, changed]

theorem absent_or_replaced_anchor_fences_provisional_workspace (before current : ForkEvidence)
    (changed : before.anchor ≠ current.anchor) :
    canPublish before current = false := by simp [canPublish, changed]

end Smithers.SnapshotProjection
