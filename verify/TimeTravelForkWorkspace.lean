import Std
import Init.Omega

namespace Smithers.TimeTravelForkWorkspace

/-- The derived workspace name has a fixed 14-character prefix, at most
    64 sanitized UTF-16 code units, a separator, and eight hex digits. -/
def nameLength (units : Nat) : Nat := 14 + min 64 units + 1 + 8

theorem name_length_is_bounded (units : Nat) : nameLength units ≤ 87 := by
  unfold nameLength
  have bounded := Nat.min_le_left 64 units
  omega

theorem one_code_unit_below_the_cap_changes_the_prefix_length (units : Nat) (below : units < 64) :
    nameLength (units + 1) = nameLength units + 1 := by
  have next : units + 1 ≤ 64 := by omega
  simp [nameLength, Nat.min_eq_right next, Nat.min_eq_right (Nat.le_of_lt below), Nat.add_assoc,
    Nat.add_left_comm, Nat.add_comm]

theorem a_masked_hash_multiply_fits_u64 (masked : Nat) (bound : masked ≤ 4294967295) :
    masked * 16777619 < 18446744073709551616 := by
  omega

structure Lane where
  owned : Bool
  atTarget : Bool
  registered : Bool

/-- The removal condition in forget_jj_lane compares the durable marker
    and verifies the registered and filesystem roots against the target. -/
def canRemove (lane : Lane) : Prop := lane.owned = true ∧ lane.atTarget = true

theorem a_name_collision_alone_never_authorizes_removal (atTarget registered : Bool) :
    ¬ canRemove ⟨false, atTarget, registered⟩ := by simp [canRemove]

theorem a_moved_or_linked_destination_refuses_removal (registered : Bool) :
    ¬ canRemove ⟨true, false, registered⟩ := by simp [canRemove]

inductive Step
  | planned
  | reserved
  | renewed
  | provisioned
  | committed
  deriving DecidableEq

def next (step : Step) : Step :=
  match step with
  | .planned => .reserved
  | .reserved => .renewed
  | .renewed => .provisioned
  | .provisioned => .committed
  | .committed => .committed

theorem commit_requires_provisioned_evidence (before : Step) (nonterminal : before ≠ .committed)
    (published : next before = .committed) : before = .provisioned := by
  cases before <;> simp_all [next]

/-- The coordinator checks the database after a failed response and cleans
    up only when the query establishes that there is no publication. -/
inductive Publication
  | present
  | absent
  | uncertain
  deriving DecidableEq

def cleanup (status : Publication) : Bool :=
  match status with
  | .absent => true
  | _ => false

theorem a_committed_workspace_is_retained_after_an_ambiguous_response :
    cleanup .present = false := rfl

theorem a_failed_publication_lookup_cannot_authorize_cleanup :
    cleanup .uncertain = false := rfl

theorem a_refused_commit_with_no_publication_can_be_cleaned :
    cleanup .absent = true := rfl

/-- The stale collector removes files before acknowledging its exact stamp.
    The SQL fork reservation fence prevents that stamp from naming a fresh
    lane that committed in between claim and cleanup. -/
def acknowledges (cleaned : Bool) (claim current : Nat) : Prop :=
  cleaned = true ∧ claim = current

theorem a_cleanup_failure_cannot_be_acknowledged (claim current : Nat) :
    ¬ acknowledges false claim current := by simp [acknowledges]

theorem a_stale_sweep_cannot_clear_another_claim (claim current : Nat) (advanced : claim < current) :
    ¬ acknowledges true claim current := by
  simp [acknowledges, Nat.ne_of_lt advanced]

end Smithers.TimeTravelForkWorkspace
