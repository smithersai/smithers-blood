import Std
import Init.Omega

namespace Smithers.TimeTravelSnapshots

structure Coordinate where
  run : String
  lineage : String
  seq : Nat
  deriving DecidableEq

/-- at_frame compares both address members and uses an inclusive sequence
    cutoff. SQLite's ordering chooses the greatest eligible sequence. -/
def visible (requested stored : Coordinate) : Prop :=
  stored.run = requested.run ∧ stored.lineage = requested.lineage ∧ stored.seq ≤ requested.seq

theorem at_frame_includes_an_anchor_at_the_requested_sequence (frame : Coordinate) :
    visible frame frame := ⟨rfl, rfl, Nat.le_refl _⟩

theorem at_frame_cannot_read_a_future_anchor (requested stored : Coordinate)
    (future : requested.seq < stored.seq) : ¬ visible requested stored := by
  intro h
  have earlier := h.2.2
  omega

theorem a_different_run_cannot_supply_an_anchor (requested stored : Coordinate)
    (other : stored.run ≠ requested.run) : ¬ visible requested stored := by
  intro h
  exact other h.1

theorem a_different_lineage_cannot_supply_an_anchor (requested stored : Coordinate)
    (other : stored.lineage ≠ requested.lineage) : ¬ visible requested stored := by
  intro h
  exact other h.2.1

def closest (requested selected : Coordinate) (anchors : List Coordinate) : Prop :=
  selected ∈ anchors ∧ visible requested selected ∧
    ∀ candidate ∈ anchors, visible requested candidate → candidate.seq ≤ selected.seq

theorem an_eligible_newer_anchor_displaces_an_older_anchor
    (requested older newer : Coordinate) (anchors : List Coordinate)
    (present : newer ∈ anchors) (eligible : visible requested newer) (newerSeq : older.seq < newer.seq) :
    ¬ closest requested older anchors := by
  intro h
  have bound := h.2.2 newer present eligible
  omega

theorem latest_per_lineage_uses_the_same_scope_as_frame_reads
    (requested selected : Coordinate) (anchors : List Coordinate) (h : closest requested selected anchors) :
    selected.run = requested.run ∧ selected.lineage = requested.lineage :=
  ⟨h.2.1.1, h.2.1.2.1⟩

/-- The SQL primary key contains each coordinate member. An upsert replaces
    all optional fields at that key, preserving unrelated anchors. -/
structure Anchor where
  change : String
  operation : Option String
  plan : Option String
  deriving DecidableEq

def upsert (prior : Coordinate → Option Anchor) (key : Coordinate) (stored : Anchor)
    (query : Coordinate) : Option Anchor :=
  if key = query then some stored else prior query

theorem an_upsert_replaces_the_full_anchor (prior : Coordinate → Option Anchor) (key : Coordinate)
    (anchor : Anchor) : upsert prior key anchor key = some anchor := by
  simp [upsert]

theorem an_upsert_does_not_move_an_unrelated_anchor (prior : Coordinate → Option Anchor)
    (key query : Coordinate) (anchor : Anchor) (other : key ≠ query) :
    upsert prior key anchor query = prior query := by
  simp [upsert, other]

theorem omitted_metadata_removes_old_pointer_values (prior : Coordinate → Option Anchor)
    (key : Coordinate) (change : String) :
    (upsert prior key ⟨change, none, none⟩ key).map Anchor.operation = some none ∧
    (upsert prior key ⟨change, none, none⟩ key).map Anchor.plan = some none := by
  simp [upsert]

/-- record_in and apply_schema share their caller's SQLite write transaction.
    When publication fails, the earlier read image survives. -/
def published {α : Type} (before staged : α) (commit : Bool) : α :=
  if commit then staged else before

theorem a_failed_batch_keeps_the_previous_anchor_image (before staged : List Anchor) :
    published before staged false = before := rfl

/-- Migration 5002 assigns generation zero to an archived coordinate that
    never carried a generation, and reserves one for the current history
    only when it had no existing generation row. -/
def recordGeneration (old : Option Nat) : Nat := old.getD 1

theorem a_legacy_archive_does_not_reuse_the_current_generation :
    0 < recordGeneration none := by decide

theorem migration_preserves_any_already_recorded_history_generation (old : Nat) :
    recordGeneration (some old) = old := rfl

end Smithers.TimeTravelSnapshots
