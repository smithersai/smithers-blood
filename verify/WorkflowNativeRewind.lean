import Std
import Init.Omega

namespace Smithers.WorkflowNativeRewind

structure Envelope (Value : Type) where
  plan : String
  payload : Value
  origins : List String
  result : Option Value

/-- The native rewind frame has the validated current definition and
    payload. rewind_workflow_state clears the settlement and keeps
    immutable attempt-key origins from the current run. -/
def restore (current historical : Envelope Value) : Envelope Value :=
  { historical with result := none, origins := current.origins }

theorem a_rewound_workflow_will_recompute_its_result (current historical : Envelope Value) :
    (restore current historical).result = none := rfl

theorem an_inherited_attempt_origin_is_not_erased (current historical : Envelope Value) :
    (restore current historical).origins = current.origins := rfl

theorem the_source_identity_survives_the_rewind (current historical : Envelope Value)
    (matchedPlan : current.plan = historical.plan) (matchedPayload : current.payload = historical.payload) :
    (restore current historical).plan = current.plan ∧ (restore current historical).payload = current.payload := by
  simp [restore, matchedPlan, matchedPayload]

/-- A non-replayable attempt is safe to keep only if its start
    and a finish for that same identity survive the cut. -/
def blocked (cut started : Nat) (irreversible finished : Bool) : Prop :=
  irreversible = true ∧ (cut < started ∨ finished = false)

theorem a_nonreplayable_attempt_after_the_frame_refuses_rewind (cut started : Nat)
    (finished : Bool) (after : cut < started) : blocked cut started true finished :=
  ⟨rfl, Or.inl after⟩

theorem an_unsettled_irreversible_attempt_refuses_rewind (cut started : Nat) :
    blocked cut started true false := ⟨rfl, Or.inr rfl⟩

theorem retaining_a_completed_irreversible_attempt_is_admissible (cut started : Nat)
    (retained : started ≤ cut) : ¬ blocked cut started true true := by
  simp [blocked, Nat.not_lt.mpr retained]

theorem replayable_attempts_do_not_trigger_this_guard (cut started : Nat) (finished : Bool) :
    ¬ blocked cut started false finished := by simp [blocked]

end Smithers.WorkflowNativeRewind
