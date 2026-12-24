import Std
import Init.Omega

namespace Smithers.TimeTravelLineage

/-- edge_crosses checks the cutoff at the root. The coordinate of an
    attached descendant belongs to its own run and has no root cutoff. -/
def crosses (root parent child : String) (seq cutoff : Nat) : Prop :=
  child ≠ root ∧ (parent ≠ root ∨ cutoff < seq)

theorem the_origin_cannot_be_its_own_descendant (root parent : String) (seq cutoff : Nat) :
    ¬ crosses root parent root seq cutoff := by
  simp [crosses]

theorem an_edge_at_the_origin_frame_is_retained (root child : String) (frame : Nat) :
    ¬ crosses root root child frame frame := by
  simp [crosses]

theorem a_later_origin_edge_crosses (root child : String) (seq cutoff : Nat)
    (other : child ≠ root) (late : cutoff < seq) : crosses root root child seq cutoff :=
  ⟨other, Or.inr late⟩

theorem an_attached_descendant_has_its_own_coordinates (root parent child : String) (seq cutoff : Nat)
    (differentParent : parent ≠ root) (differentChild : child ≠ root) :
    crosses root parent child seq cutoff := ⟨differentChild, Or.inl differentParent⟩

/-- walk.attached is also the BFS queue; each accepted attached child adds
    one entry, and each detached report leaves the queue untouched. -/
structure Walk where
  attached : List String
  detached : List String

def includeChild (walk : Walk) (child : String) (attached : Bool) : Walk :=
  if attached then
    if child ∈ walk.attached then walk
    else { walk with attached := walk.attached ++ [child] }
  else
    if child ∈ walk.detached then walk
    else { walk with detached := walk.detached ++ [child] }

theorem duplicate_attached_evidence_cannot_open_another_walk (walk : Walk) (child : String)
    (seen : child ∈ walk.attached) : includeChild walk child true = walk := by
  simp [includeChild, seen]

theorem a_detached_edge_does_not_add_a_parent_probe (walk : Walk) (child : String) :
    (includeChild walk child false).attached = walk.attached := by
  by_cases h : child ∈ walk.detached <;> simp [includeChild, h]

theorem adding_an_attached_child_preserves_every_prior_parent_probe (walk : Walk)
    (prior child : String) (present : prior ∈ walk.attached) :
    prior ∈ (includeChild walk child true).attached := by
  by_cases h : child ∈ walk.attached <;> simp [includeChild, h, present]

/-- SQL only accepts a successful child claim issued in its own run stream
    and refuses copied handoff evidence. The booleans represent the matched
    journal event and copied-event prefix predicates in edge_query. -/
def acceptsChild (stream claimed : String) (successful childEvent : Bool) : Prop :=
  stream = claimed ∧ successful = true ∧ childEvent = true

theorem a_foreign_stream_cannot_supply_child_provenance (stream claimed : String) (success kind : Bool)
    (different : stream ≠ claimed) : ¬ acceptsChild stream claimed success kind := by
  simp [acceptsChild, different]

theorem an_unsettled_spawn_cannot_supply_child_provenance (stream : String) :
    ¬ acceptsChild stream stream false true := by
  simp [acceptsChild]

def acceptsHandoff (handedOff copied : Bool) : Bool := handedOff && !copied

theorem a_copied_handoff_does_not_create_a_second_continuation :
    acceptsHandoff true true = false := rfl

end Smithers.TimeTravelLineage
