import Std

namespace Smithers.Scheduling

def maxSafe : Nat := 9007199254740991

/-- The guards in the Blood admission scan, expressed over natural counts. -/
def mayAdmit (stepLimit agentLimit heldSteps heldAgents steps agents : Nat) (agent : Bool) : Prop :=
  steps < stepLimit - heldSteps ∧ (agent = true → agents < agentLimit - heldAgents)

theorem admitted_step_fits
    (h : mayAdmit stepLimit agentLimit heldSteps heldAgents steps agents agent) :
    heldSteps + steps + 1 ≤ stepLimit := by
  unfold mayAdmit at h
  omega

theorem admitted_agent_fits
    (h : mayAdmit stepLimit agentLimit heldSteps heldAgents steps agents true) :
    heldAgents + agents + 1 ≤ agentLimit := by
  have permit := h.2 rfl
  omega

theorem overcommitted_step_has_no_admission
    (h : stepLimit ≤ heldSteps) :
    ¬mayAdmit stepLimit agentLimit heldSteps heldAgents steps agents agent := by
  intro permit
  have fits := admitted_step_fits permit
  omega

theorem ordinary_step_uses_only_step_capacity
    (h : steps < stepLimit - heldSteps) :
    mayAdmit stepLimit agentLimit heldSteps heldAgents steps agents false := by
  exact ⟨h, by intro impossible; contradiction⟩

/-- Every prefix of a scan counts only admissions. Deferrals leave both counts unchanged. -/
inductive Admitted (stepLimit agentLimit heldSteps heldAgents : Nat) : Nat → Nat → Prop
  | empty : Admitted stepLimit agentLimit heldSteps heldAgents 0 0
  | step (prior : Admitted stepLimit agentLimit heldSteps heldAgents steps agents)
      (permit : mayAdmit stepLimit agentLimit heldSteps heldAgents steps agents false) :
      Admitted stepLimit agentLimit heldSteps heldAgents (steps + 1) agents
  | agent (prior : Admitted stepLimit agentLimit heldSteps heldAgents steps agents)
      (permit : mayAdmit stepLimit agentLimit heldSteps heldAgents steps agents true) :
      Admitted stepLimit agentLimit heldSteps heldAgents (steps + 1) (agents + 1)

theorem scan_preserves_capacity
    (stepBound : heldSteps ≤ stepLimit) (agentBound : heldAgents ≤ agentLimit)
    (scan : Admitted stepLimit agentLimit heldSteps heldAgents steps agents) :
    heldSteps + steps ≤ stepLimit ∧ heldAgents + agents ≤ agentLimit := by
  induction scan with
  | empty => simpa using And.intro stepBound agentBound
  | step _ permit prior =>
    exact ⟨by simpa [Nat.add_assoc] using admitted_step_fits permit, prior.2⟩
  | agent _ permit _ =>
    simpa [Nat.add_assoc] using And.intro (admitted_step_fits permit) (admitted_agent_fits permit)

/-- An admitted agent consumes one permit of each kind. A normal step consumes one. -/
theorem subset_preserved (h : agents ≤ steps) (agent : Bool) :
    agents + (if agent then 1 else 0) ≤ steps + 1 := by
  cases agent <;> simp <;> omega

/-- Deferral saturates the age without moving it backward or past the wire bound. -/
theorem deferred_age (h : waited ≤ maxSafe) :
    waited ≤ min maxSafe (waited + 1) ∧ min maxSafe (waited + 1) ≤ maxSafe := by
  omega

/-- Ranking adds validated priority and age before comparing, using signed 64-bit arithmetic. -/
theorem exact_score_in_i64 (priority waited : Int)
    (lo : -(maxSafe : Int) ≤ priority) (hi : priority ≤ (maxSafe : Int))
    (nonnegative : 0 ≤ waited) (cap : waited ≤ (maxSafe : Int)) :
    -(2 ^ 63 : Int) ≤ priority + waited ∧ priority + waited < (2 ^ 63 : Int) := by
  unfold maxSafe at *
  omega

/-- A vertex becomes ready exactly when its final direct predecessor settles. -/
theorem release_last_dependency (remaining : Nat) (waiting : 0 < remaining) :
    remaining - 1 = 0 ↔ remaining = 1 := by
  omega

#print axioms admitted_step_fits
#print axioms admitted_agent_fits
#print axioms overcommitted_step_has_no_admission
#print axioms ordinary_step_uses_only_step_capacity
#print axioms scan_preserves_capacity
#print axioms subset_preserved
#print axioms deferred_age
#print axioms exact_score_in_i64
#print axioms release_last_dependency

end Smithers.Scheduling
