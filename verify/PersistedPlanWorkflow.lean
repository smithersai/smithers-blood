import Std
import Init.Omega

namespace Smithers.PersistedPlanWorkflow

/-- pure_step is the gate before material is translated to executable input.
    These Booleans stand for the verified node tier and the presence of any
    authority, external effect, placement or nondeterminism declaration. -/
def pureStep (sealed step effects permissions placement nondeterministic : Bool) : Bool :=
  sealed && step && !effects && !permissions && !placement && !nondeterministic

theorem a_reversible_effect_tier_requires_a_different_import_path
    (step effects permissions placement nondeterministic : Bool) :
    pureStep false step effects permissions placement nondeterministic = false := rfl

theorem an_effect_declaration_is_never_executed_by_the_pure_importer
    (sealed step permissions placement nondeterministic : Bool) :
    pureStep sealed step true permissions placement nondeterministic = false := by
  simp [pureStep]

theorem a_capability_or_layer_declaration_is_never_dropped
    (sealed step effects placement nondeterministic : Bool) :
    pureStep sealed step effects true placement nondeterministic = false := by
  simp [pureStep]

theorem a_different_placement_requires_a_different_import_path
    (sealed step effects permissions nondeterministic : Bool) :
    pureStep sealed step effects permissions true nondeterministic = false := by
  simp [pureStep]

/-- read_slot interprets a zero-based PlannedInput after the leading Literal.
    Trailing Pending inputs never enter this index stream. -/
def slotMatches (slot next inputs : Nat) : Prop := slot < inputs ∧ slot = next

theorem accepted_slot_selects_an_in_bounds_input_after_the_template
    (slot next inputs : Nat) (accepted : slotMatches slot next inputs) :
    next + 1 < inputs + 1 := by
  have same := accepted.2
  have available := accepted.1
  omega

theorem a_repeated_slot_is_refused_after_the_cursor_advances
    (slot next inputs : Nat) (accepted : slotMatches slot next inputs) :
    ¬ slotMatches slot (next + 1) inputs := by
  have same := accepted.2
  unfold slotMatches
  omega

theorem a_slot_cannot_skip_an_occurrence (slot next inputs : Nat) (gap : next < slot) :
    ¬ slotMatches slot next inputs := by
  unfold slotMatches
  omega

/-- workflow_projection visits a verified topological order backwards. Every
    processed node must already be reachable, and it contributes all its
    earlier material dependencies to the remaining traversal. -/
def reachableStep (id : Nat) (dependsOn known : List Nat) : Option (List Nat) :=
  if id ∈ known then some (dependsOn ++ known) else none

theorem a_disconnected_node_refuses_projection (id : Nat) (deps known : List Nat)
    (missing : id ∉ known) : reachableStep id deps known = none := by
  simp [reachableStep, missing]

theorem a_reachable_node_marks_each_dependency (id dep : Nat) (deps known next : List Nat)
    (accepted : reachableStep id deps known = some next) (prerequisite : dep ∈ deps) :
    dep ∈ next := by
  unfold reachableStep at accepted
  split at accepted
  · injection accepted with eq
    rw [← eq]
    exact List.mem_append.mpr (Or.inl prerequisite)
  · simp at accepted

theorem a_reachable_node_preserves_the_earlier_frontier (id seen : Nat) (deps known next : List Nat)
    (accepted : reachableStep id deps known = some next) (present : seen ∈ known) :
    seen ∈ next := by
  unfold reachableStep at accepted
  split at accepted
  · injection accepted with eq
    rw [← eq]
    exact List.mem_append.mpr (Or.inr present)
  · simp at accepted

end Smithers.PersistedPlanWorkflow
