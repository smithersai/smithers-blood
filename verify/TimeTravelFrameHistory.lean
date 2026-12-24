import Std
import Init.Omega

namespace Smithers.TimeTravelFrameHistory

/-- The WHERE clause in attempt_refs applies the coordinate and recognizes
    untagged records or journal history inherited through a retained fork. -/
def visible (seq frame : Nat) (lineage : Option String) (requested : String) (inherited : Bool) : Prop :=
  seq ≤ frame ∧ (inherited = true ∨ lineage = none ∨ lineage = some requested)

theorem no_attempt_after_the_requested_frame_is_visible (seq frame : Nat) (lineage : Option String)
    (requested : String) (inherited : Bool) (future : frame < seq) :
    ¬ visible seq frame lineage requested inherited := by
  intro h
  have earlier := h.1
  omega

theorem an_untagged_attempt_remains_visible_at_its_boundary (seq : Nat) (requested : String) :
    visible seq seq none requested false := ⟨Nat.le_refl _, Or.inr (Or.inl rfl)⟩

theorem an_ordinary_run_cannot_import_another_lineages_attempt (seq frame : Nat) (written requested : String)
    (different : written ≠ requested) : ¬ visible seq frame (some written) requested false := by
  simp [visible, different]

theorem an_inherited_attempt_still_has_an_inclusive_sequence_boundary (seq frame : Nat)
    (written requested : String) (within : seq ≤ frame) :
    visible seq frame (some written) requested true := ⟨within, Or.inl rfl⟩

/-- attempt_refs appends a tuple only the first time it appears in the
    ordered selected prefix, irrespective of later settlement status. -/
def admit (seen : List (String × Nat)) (attempt : String × Nat) : List (String × Nat) :=
  if attempt ∈ seen then seen else seen ++ [attempt]

theorem duplicate_started_records_keep_one_attempt (seen : List (String × Nat))
    (attempt : String × Nat) (already : attempt ∈ seen) :
    admit seen attempt = seen := by
  simp [admit, already]

theorem another_attempt_number_can_share_the_same_key (key : String) (first later : Nat)
    (different : later ≠ first) : admit [(key, first)] (key, later) = [(key, first), (key, later)] := by
  simp [admit, different]

/-- archive_has selects by run and sequence with an optional generation.
    Zero is an explicit archive generation, separate from an absent filter. -/
def archiveMatch (run rowRun : String) (seq rowSeq rowGeneration : Nat)
    (generation : Option Nat) : Prop :=
  run = rowRun ∧ seq = rowSeq ∧ (generation = none ∨ generation = some rowGeneration)

theorem an_unspecified_archive_generation_allows_any_matching_row (run : String) (seq generation : Nat) :
    archiveMatch run run seq seq generation none := ⟨rfl, rfl, Or.inl rfl⟩

theorem generation_zero_cannot_match_a_later_archive (run : String) (seq generation : Nat)
    (later : 0 < generation) :
    ¬ archiveMatch run run seq seq generation (some 0) := by
  have notZero : 0 ≠ generation := by omega
  simp [archiveMatch, notZero]

theorem identical_offsets_in_different_runs_are_independent (run rowRun : String)
    (seq generation : Nat) (different : run ≠ rowRun) :
    ¬ archiveMatch run rowRun seq seq generation none := by
  simp [archiveMatch, different]

end Smithers.TimeTravelFrameHistory
