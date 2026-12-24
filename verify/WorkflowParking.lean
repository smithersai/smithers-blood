import Std

namespace Smithers.WorkflowParking

/-- `Graph.admit_before_parking` partitions the dependency-ready frontier.
When an ordinary candidate fits a permit, policy considers that partition
before a step that may park the entire run. -/
def candidates (ready : List (Nat × Bool)) (ordinaryFits : Bool) : List (Nat × Bool) :=
  if ordinaryFits then ready.filter Prod.snd else ready

theorem a_parking_step_waits_for_runnable_ordinary_work (ready : List (Nat × Bool)) (id : Nat) :
    (id, false) ∉ candidates ready true := by
  simp [candidates]

theorem an_ordinary_candidate_remains_eligible (ready : List (Nat × Bool)) (id : Nat)
    (present : (id, true) ∈ ready) :
    (id, true) ∈ candidates ready true := by
  simpa [candidates] using present

theorem without_a_fitting_ordinary_candidate_the_normal_frontier_is_used (ready : List (Nat × Bool)) :
    candidates ready false = ready := rfl

theorem preferred_frontier_never_introduces_a_step (ready : List (Nat × Bool)) (ordinaryFits : Bool)
    (candidate : Nat × Bool) (admissible : candidate ∈ candidates ready ordinaryFits) :
    candidate ∈ ready := by
  cases ordinaryFits <;> simp_all [candidates]

end Smithers.WorkflowParking
