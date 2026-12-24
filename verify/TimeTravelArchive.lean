import Std
import Init.Omega

namespace Smithers.TimeTravelArchive

structure Owner where
  host : String
  pid : Nat
  nonce : String
  deriving DecidableEq

/-- The owner tuple read by check_rewind_owner under the writer lock.
    Missing and terminal child runs have no live owner to supersede. -/
def authorized (expected current : Option Owner) (attached terminal missing : Bool) : Prop :=
  (attached = true ∧ (terminal = true ∨ missing = true)) ∨
  ∃ owner, expected = some owner ∧ current = some owner

theorem root_accepts_only_the_exact_owner (expected current : Owner) :
    authorized (some expected) (some current) false false false ↔ expected = current := by
  simp [authorized, Option.some.injEq, eq_comm]

theorem a_missing_root_is_never_authorized (owner : Owner) :
    ¬ authorized (some owner) none false false true := by simp [authorized]

theorem an_unowned_active_child_blocks_the_cut (current : Option Owner) :
    ¬ authorized none current true false false := by simp [authorized]

theorem a_terminal_child_does_not_require_a_lease :
    authorized none none true true false :=
  Or.inl ⟨rfl, Or.inl rfl⟩

/-- archive_rewind_tail uses the same strict cutoff for the archive insert
    and deletion. A negative cutoff empties a carried child's journal. -/
def keep (cut : Int) (seq : Nat) : Bool := Int.ofNat seq ≤ cut
def archive (cut : Int) (seq : Nat) : Bool := cut < Int.ofNat seq

theorem the_frame_itself_remains_in_the_live_prefix (seq : Nat) :
    keep seq seq = true ∧ archive seq seq = false := by
  simp [keep, archive]

theorem a_tail_record_cannot_remain_live (cut : Int) (seq : Nat) (beyond : archive cut seq = true) :
    keep cut seq = false := by
  simp [archive] at beyond
  simp [keep, Int.not_le.mpr beyond]

theorem a_prefix_record_cannot_be_archived_for_this_cut (cut : Int) (seq : Nat)
    (retained : keep cut seq = true) : archive cut seq = false := by
  simp [keep] at retained
  simp [archive, Int.not_lt.mpr retained]

theorem a_child_cut_at_negative_one_archives_every_record (seq : Nat) : archive (-1) seq = true := by
  have nonnegative : 0 ≤ Int.ofNat seq := Int.natCast_nonneg seq
  simp [archive]
  omega

theorem different_generations_have_distinct_archive_keys (run : String) (seq old next : Nat) (advanced : old < next) :
    (run, old, seq) ≠ (run, next, seq) := by
  simp [Nat.ne_of_lt advanced]

/-- The future attempt is deleted. A started attempt with no finish
    receipt loses its terminal facts unless a successful crossing
    already authorizes its cached outcome inside this prefix. -/
def outcomePolicy (started finished crossed : Bool) : Option Bool :=
  if started then some (finished || crossed) else none

theorem an_attempt_without_a_start_does_not_survive (finished crossed : Bool) :
    outcomePolicy false finished crossed = none := rfl

theorem an_admitted_incomplete_attempt_loses_a_future_outcome :
    outcomePolicy true false false = some false := rfl

theorem a_successful_retained_crossing_preserves_its_outcome :
    outcomePolicy true false true = some true := rfl

theorem a_finished_attempt_preserves_its_outcome (crossed : Bool) :
    outcomePolicy true true crossed = some true := rfl

def boundedTotal (prior count : Nat) : Prop := prior ≤ 9007199254740991 ∧ count ≤ 9007199254740991 - prior

theorem an_admitted_accumulation_fits_the_interoperable_integer_range (prior count : Nat)
    (admitted : boundedTotal prior count) : prior + count ≤ 9007199254740991 := by
  have priorBound := admitted.1
  have countBound := admitted.2
  omega

/-- The writer must match both row counts before COMMIT. These counts
    come from SQLite changes() for the validated suffix on one connection. -/
def commitAllowed (expected copied removed : Nat) (fenced receiptsRecorded : Bool) : Prop :=
  expected = copied ∧ expected = removed ∧ fenced = true ∧ receiptsRecorded = true

theorem an_ignored_archive_insert_blocks_commit (expected copied removed : Nat)
    (fenced receiptsRecorded : Bool) (short : copied < expected) :
    ¬ commitAllowed expected copied removed fenced receiptsRecorded := by
  intro h
  have equal := h.1
  omega

theorem an_ignored_journal_deletion_blocks_commit (expected copied removed : Nat)
    (fenced receiptsRecorded : Bool) (short : removed < expected) :
    ¬ commitAllowed expected copied removed fenced receiptsRecorded := by
  intro h
  have equal := h.2.1
  omega

theorem a_receipt_failure_blocks_commit (expected copied removed : Nat) (fenced : Bool) :
    ¬ commitAllowed expected copied removed fenced false := by simp [commitAllowed]

end Smithers.TimeTravelArchive
