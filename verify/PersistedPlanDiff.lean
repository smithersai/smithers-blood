import Std

namespace Smithers.PersistedPlanDiff

/-- The consumed bit and the result ordinal in pair_ordinals change together.
    Verified plan IDs are unique. Each earlier ordinal belongs to exactly one
    key group and each group preserves the earlier plan's order. -/
def consume (used : List Nat) (ordinal : Nat) : List Nat :=
  if ordinal ∈ used then used else ordinal :: used

theorem consume_preserves_reservations (used : List Nat) (ordinal reserved : Nat)
    (present : reserved ∈ used) : reserved ∈ consume used ordinal := by
  unfold consume
  split <;> simp_all

theorem consume_reserves_the_selected_ordinal (used : List Nat) (ordinal : Nat) :
    ordinal ∈ consume used ordinal := by
  unfold consume
  split <;> simp_all

theorem newly_consumed_ordinal_cannot_be_taken_twice (used : List Nat) (ordinal : Nat) :
    consume (consume used ordinal) ordinal = consume used ordinal := by
  unfold consume at *
  by_cases h : ordinal ∈ used <;> simp [h]

theorem consume_preserves_unique_ownership (used : List Nat) (ordinal : Nat)
    (unique : used.Nodup) : (consume used ordinal).Nodup := by
  unfold consume
  split <;> simp_all

/-- The production per-key cursor skips previously consumed entries. An
    entry skipped or passed by a cursor stays consumed throughout the diff. -/
def firstFree (used : List Nat) : List Nat → Option Nat
  | [] => none
  | ordinal :: tail => if ordinal ∈ used then firstFree used tail else some ordinal

theorem exhausted_group_returns_none (used group : List Nat)
    (full : ∀ ordinal ∈ group, ordinal ∈ used) : firstFree used group = none := by
  induction group with
  | nil => rfl
  | cons head tail ih =>
    simp [firstFree, full head (by simp), ih (fun n h => full n (by simp [h]))]

theorem reserved_head_is_skipped (used tail : List Nat) (head : Nat)
    (reserved : head ∈ used) : firstFree used (head :: tail) = firstFree used tail := by
  simp [firstFree, reserved]

theorem available_head_precedes_every_later_candidate (used tail : List Nat) (head : Nat)
    (free : head ∉ used) : firstFree used (head :: tail) = some head := by
  simp [firstFree, free]

theorem fifo_never_returns_a_reserved_ordinal (used group : List Nat) (ordinal : Nat)
    (picked : firstFree used group = some ordinal) : ordinal ∈ group ∧ ordinal ∉ used := by
  induction group with
  | nil => simp [firstFree] at picked
  | cons head tail ih =>
    by_cases reserved : head ∈ used
    · simp [firstFree, reserved] at picked
      have result := ih picked
      exact ⟨List.mem_cons_of_mem _ result.1, result.2⟩
    · simp [firstFree, reserved] at picked
      subst ordinal
      exact ⟨by simp, reserved⟩

/-- A later pass can select an ordinal only when the next node has no
    earlier pair. The rekey pass is additionally blocked by used evidence. -/
def retain (before candidate : Option Nat) : Option Nat := before.or candidate

def rekey (before candidate : Option Nat) (used : List Nat) : Option Nat :=
  retain before (candidate.filter fun ordinal => ordinal ∉ used)

theorem exact_pair_survives_the_move_pass (ordinal : Nat) (candidate : Option Nat) :
    retain (some ordinal) candidate = some ordinal := rfl

theorem a_moved_pair_survives_the_rekey_pass (ordinal : Nat) (candidate : Option Nat)
    (used : List Nat) : rekey (some ordinal) candidate used = some ordinal := rfl

theorem same_id_rekey_cannot_steal_an_earlier_pair (ordinal : Nat) (used : List Nat)
    (reserved : ordinal ∈ used) : rekey none (some ordinal) used = none := by
  simp [rekey, retain, reserved]

theorem remaining_same_id_is_available_for_rekey (ordinal : Nat) (used : List Nat)
    (free : ordinal ∉ used) : rekey none (some ordinal) used = some ordinal := by
  simp [rekey, retain, free]

/-- A reference names a node ID. Its attribution compares the keys at that
    ID in the two plans even if FIFO pairing found the same content elsewhere. -/
def inputChanged (sameField reference : Bool) (keyAtOldId : Option Nat) (keyAtNewId : Nat) :
    Bool :=
  !sameField || (reference && keyAtOldId != some keyAtNewId)

theorem unchanged_reference_tracks_its_upstream_id (old new : Nat) (changed : old ≠ new) :
    inputChanged true true (some old) new = true := by
  simp [inputChanged, changed]

theorem literal_has_no_upstream_attribution (previous : Option Nat) (next : Nat) :
    inputChanged true false previous next = false := rfl

theorem direct_input_change_needs_no_upstream_change (ref : Bool) (key : Nat) :
    inputChanged false ref (some key) key = true := rfl

end Smithers.PersistedPlanDiff
