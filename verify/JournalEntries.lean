import Std

namespace Smithers.JournalEntries

def cursor (after : Option Nat) : Int :=
  match after with
  | none => -1
  | some sequence => Int.ofNat sequence

/-- Branch structure of `stale_cursor`. Zero is the first valid sequence. -/
def stale (after : Option Nat) (floor : Nat) : Prop :=
  0 < floor ∧ match after with
    | none => True
    | some sequence => sequence < floor - 1

theorem stale_iff_missing_predecessor (after : Option Nat) (floor : Nat) :
    stale after floor ↔ cursor after + 1 < Int.ofNat floor := by
  cases after with
  | none => simp [stale, cursor]
  | some sequence =>
    change (0 < floor ∧ sequence < floor - 1) ↔ (sequence : Int) + 1 < (floor : Int)
    omega

/-- The `LIMIT limit + 1` scan retains at most `limit` event bodies. -/
def scanned (count limit : Nat) : Nat := min count (limit + 1)

theorem one_extra_candidate_is_sufficient (count limit : Nat) :
    limit < scanned count limit ↔ limit < count := by
  simp [scanned, Nat.lt_min]

theorem retained_bodies_are_bounded (count limit : Nat) :
    min (scanned count limit) limit ≤ limit := by
  exact Nat.min_le_right _ _

/-- Descending pages permit an old cursor only with one matching lookahead row. -/
def rejectCompaction (old descending : Bool) (count limit : Nat) : Prop :=
  old = true ∧ (descending = false ∨ scanned count limit ≤ limit)

theorem desc_compaction_gate (old : Bool) (count limit : Nat) :
    rejectCompaction old true count limit ↔ old = true ∧ count ≤ limit := by
  have countAtMost : scanned count limit ≤ limit ↔ count ≤ limit := by
    simpa only [Nat.not_lt] using not_congr (one_extra_candidate_is_sufficient count limit)
  simp [rejectCompaction, countAtMost]

/-- When the cumulative limit accepts a field bundle, subtraction cannot underflow. -/
theorem admitted_bytes_debit_exactly (remaining bytes : Nat) (h : bytes ≤ remaining) :
    remaining - bytes + bytes = remaining := by
  exact Nat.sub_add_cancel h

/-- The checkpoint query sorts by descending sequence and reads its head. -/
theorem descending_head_is_latest (latest : Nat) (older : List Nat)
    (ordered : List.Pairwise (fun a b : Nat => b ≤ a) (latest :: older)) :
    ∀ sequence ∈ latest :: older, sequence ≤ latest := by
  intro sequence present
  rcases List.mem_cons.mp present with same | rest
  · exact same.symm ▸ Nat.le_refl latest
  · exact (List.pairwise_cons.mp ordered).1 sequence rest

#print axioms stale_iff_missing_predecessor
#print axioms one_extra_candidate_is_sufficient
#print axioms retained_bodies_are_bounded
#print axioms desc_compaction_gate
#print axioms admitted_bytes_debit_exactly
#print axioms descending_head_is_latest

end Smithers.JournalEntries
