import Std

namespace Smithers.HumanTask

/-- The indexes in `ranking` are produced only by exact option lookup. A
seen index is refused before its mark can be written again. -/
def checkRanking (choices : List Nat) : List Nat → List Nat → Bool
  | _, [] => true
  | seen, item :: rest =>
    choices.contains item && !seen.contains item && checkRanking choices (item :: seen) rest

theorem ranking_membership (choices : List Nat) (seen entries : List Nat)
    (accepted : checkRanking choices seen entries = true) :
    ∀ item ∈ entries, item ∈ choices := by
  induction entries generalizing seen with
  | nil => simp
  | cons head tail ih =>
    simp [checkRanking] at accepted
    intro item present
    rcases List.mem_cons.mp present with equal | later
    · exact equal ▸ accepted.1.1
    · exact ih (head :: seen) accepted.2 item later

theorem ranking_disjoint (choices : List Nat) (seen entries : List Nat)
    (accepted : checkRanking choices seen entries = true) :
    ∀ item ∈ entries, item ∉ seen := by
  induction entries generalizing seen with
  | nil => simp
  | cons head tail ih =>
    simp [checkRanking] at accepted
    intro item present
    rcases List.mem_cons.mp present with equal | later
    · exact equal ▸ accepted.1.2
    · intro prior
      exact ih (head :: seen) accepted.2 item later (List.mem_cons_of_mem head prior)

theorem ranking_distinct (choices : List Nat) (seen entries : List Nat)
    (accepted : checkRanking choices seen entries = true) :
    entries.Nodup := by
  induction entries generalizing seen with
  | nil => simp
  | cons head tail ih =>
    simp [checkRanking] at accepted
    refine List.nodup_cons.mpr ⟨?_, ih (head :: seen) accepted.2⟩
    intro duplicate
    exact ranking_disjoint choices (head :: seen) tail accepted.2 head duplicate (by simp)

def acceptRanking (choices entries : List Nat) : Bool :=
  checkRanking choices [] choices && (entries.length == choices.length) && checkRanking choices [] entries

theorem accepted_rank_has_exact_cardinality (choices entries : List Nat)
    (accepted : acceptRanking choices entries = true) :
    entries.length = choices.length := by
  simp [acceptRanking] at accepted
  exact accepted.1.2

theorem accepted_rank_cannot_repeat_an_option (choices entries : List Nat)
    (accepted : acceptRanking choices entries = true) :
    choices.Nodup ∧ entries.Nodup := by
  simp [acceptRanking] at accepted
  exact ⟨ranking_distinct choices [] choices accepted.1.1, ranking_distinct choices [] entries accepted.2⟩

theorem accepted_rank_cannot_add_an_option (choices entries : List Nat)
    (accepted : acceptRanking choices entries = true) :
    ∀ item ∈ entries, item ∈ choices := by
  simp [acceptRanking] at accepted
  exact ranking_membership choices [] entries accepted.2

theorem accepted_rank_is_a_permutation (choices entries : List Nat)
    (accepted : acceptRanking choices entries = true) :
    entries.Perm choices := by
  obtain ⟨choicesUnique, entriesUnique⟩ := accepted_rank_cannot_repeat_an_option choices entries accepted
  have included := accepted_rank_cannot_add_an_option choices entries accepted
  have length := accepted_rank_has_exact_cardinality choices entries accepted
  apply (List.perm_ext_iff_of_nodup entriesUnique choicesUnique).mpr
  intro item
  refine ⟨included item, fun offered => ?_⟩
  by_cases present : item ∈ entries
  · exact present
  · have subset : entries ⊆ choices.erase item := by
      intro other member
      have distinct : other ≠ item := fun equal => present (equal ▸ member)
      exact (List.mem_erase_of_ne distinct).mpr (included other member)
    have shorter := entriesUnique.length_le_of_subset subset
    rw [List.length_erase_of_mem offered] at shorter
    have nonempty := List.length_pos_of_mem offered
    omega

/-- `object_issue` preflights the number of members against these three
independent residual budgets. The byte allowance accounts for at least
five bytes per field after the first structural byte. -/
def allowance (members nodes bytes : Nat) : Nat :=
  min members (min nodes ((bytes - 1) / 5))

theorem admitted_object_has_space_for_members (count members nodes bytes : Nat)
    (admitted : count ≤ allowance members nodes bytes) : count ≤ members ∧ count ≤ nodes := by
  simp [allowance, Nat.le_min] at admitted
  exact ⟨admitted.1, admitted.2.1⟩

theorem admitted_nonempty_object_has_space_for_punctuation (count members nodes bytes : Nat)
    (admitted : count ≤ allowance members nodes bytes) (nonempty : count > 0) :
    1 + 5 * count ≤ bytes := by
  simp [allowance, Nat.le_min] at admitted
  omega

theorem exceeding_one_budget_refuses_the_object (count members nodes bytes : Nat)
    (tooLarge : members < count ∨ nodes < count ∨ (bytes - 1) / 5 < count) :
    allowance members nodes bytes < count := by
  by_cases exceeded : allowance members nodes bytes < count
  · exact exceeded
  · have fits := Nat.le_of_not_gt exceeded
    simp [allowance, Nat.le_min] at fits
    omega

end Smithers.HumanTask
