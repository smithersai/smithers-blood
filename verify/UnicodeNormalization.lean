import Std
import Init.Omega

namespace Smithers.UnicodeNormalization

/-- find_record discards a non-matching midpoint and the whole half that
    cannot contain the requested ordered key. These inequalities establish
    strict progress even when the midpoint is an endpoint. -/
def midpoint (lo hi : Nat) : Nat := lo + (hi - lo) / 2

theorem midpoint_stays_within_search_range (lo hi : Nat) (openRange : lo < hi) :
    lo ≤ midpoint lo hi ∧ midpoint lo hi < hi := by
  simp [midpoint]
  omega

theorem discarding_the_lower_half_decreases_work (lo hi : Nat) (openRange : lo < hi) :
    hi - (midpoint lo hi + 1) < hi - lo := by
  have bounds := midpoint_stays_within_search_range lo hi openRange
  omega

theorem discarding_the_upper_half_decreases_work (lo hi : Nat) (openRange : lo < hi) :
    midpoint lo hi - lo < hi - lo := by
  have bounds := midpoint_stays_within_search_range lo hi openRange
  omega

/-- The blocker in nfc. A candidate composes across prior marks only if
    the last retained combining class is zero or strictly lower. -/
def admitsComposition (previous current : Nat) : Prop :=
  previous = 0 ∨ previous < current

theorem equal_nonzero_classes_block_composition (rank : Nat) (nonzero : rank ≠ 0) :
    ¬ admitsComposition rank rank := by
  simp [admitsComposition, nonzero]

theorem a_higher_combining_class_cannot_be_crossed (previous current : Nat)
    (higher : current < previous) :
    ¬ admitsComposition previous current := by
  unfold admitsComposition
  omega

theorem zero_class_allows_a_composition_attempt (current : Nat) :
    admitsComposition 0 current := Or.inl rfl

def keepStarter (previous : Nat) (composed : Bool) (rank : Nat) : Nat :=
  if composed then previous else rank

theorem successful_composition_preserves_the_last_retained_class (previous rank : Nat) :
    keepStarter previous true rank = previous := rfl

end Smithers.UnicodeNormalization
