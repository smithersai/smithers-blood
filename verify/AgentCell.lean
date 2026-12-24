import Std
import Init.Omega

namespace Smithers.AgentCell

inductive Outcome where
  | settled | length | contentFilter | aborted | failure
  deriving DecidableEq

structure Fence where
  blood : Bool
  closed : Bool
  deriving DecidableEq

/-- cell_from_model checks the stop reason before visiting the fences.
    extract_blood_cell accepts only after all Blood fences were visited. -/
def accepts (outcome : Outcome) (fences : List Fence) : Prop :=
  outcome = .settled ∧
  (∃ fence ∈ fences, fence.blood = true) ∧
  (∀ fence ∈ fences, fence.blood = true → fence.closed = true)

theorem a_cut_off_reply_cannot_supply_a_cell (fences : List Fence) :
    ¬ accepts .length fences := by simp [accepts]

theorem an_aborted_reply_cannot_supply_a_cell (fences : List Fence) :
    ¬ accepts .aborted fences := by simp [accepts]

theorem a_complete_prefix_does_not_authorize_an_unclosed_cell (earlier later : List Fence) :
    ¬ accepts .settled (earlier ++ { blood := true, closed := false } :: later) := by
  intro accepted
  have closed := accepted.2.2 ⟨true, false⟩ (by simp) rfl
  contradiction

theorem other_languages_cannot_supply_a_cell (fences : List Fence)
    (other : ∀ fence ∈ fences, fence.blood = false) : ¬ accepts .settled fences := by
  intro accepted
  obtain ⟨fence, member, blood⟩ := accepted.2.1
  have different := other fence member
  simp [different] at blood

/-- append_cell keeps the first matching body in order. -/
def appendUnique (prior : List String) (body : String) : List String :=
  if body ∈ prior then prior else prior ++ [body]

theorem a_repeated_body_cannot_add_another_copy (prior : List String) (body : String)
    (seen : body ∈ prior) : appendUnique prior body = prior := by simp [appendUnique, seen]

theorem a_distinct_body_keeps_all_previous_bodies_in_order (prior : List String) (body : String)
    (new : body ∉ prior) : appendUnique prior body = prior ++ [body] := by simp [appendUnique, new]

theorem the_admitted_source_size_includes_its_separator (used separator body ceiling : Nat)
    (current : used ≤ ceiling) (gapFits : separator ≤ ceiling - used)
    (bodyFits : body ≤ ceiling - used - separator) : used + separator + body ≤ ceiling := by omega

end Smithers.AgentCell
