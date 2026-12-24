import Std

namespace Smithers.WorkflowNativeFork

structure Candidate (Key : Type) where
  key : Key
  presentInFork : Bool

/-- bind_attempt probes the new run's own digest before inherited digests.
    Every availability bit is read from that run's attempt store. -/
def choose (own : Candidate Key) (origins : List (Candidate Key)) : Key :=
  if own.presentInFork then own.key
  else match origins.find? (·.presentInFork) with
    | some copied => copied.key
    | none => own.key

theorem a_resumed_forks_own_attempts_take_priority (key : Key) (origins : List (Candidate Key)) :
    choose ⟨key, true⟩ origins = key := by simp [choose]

theorem an_unbacked_origin_does_not_displace_the_next_candidate (own absent : Key)
    (remaining : List (Candidate Key)) :
    choose ⟨own, false⟩ (⟨absent, false⟩ :: remaining) = choose ⟨own, false⟩ remaining := by
  simp [choose]

theorem a_backed_nearer_origin_precedes_more_distant_ones (own copied : Key)
    (others : List (Candidate Key)) :
    choose ⟨own, false⟩ (⟨copied, true⟩ :: others) = copied := by
  simp [choose]

theorem no_origins_falls_back_to_a_fresh_key (key : Key) :
    choose ⟨key, false⟩ [] = key := by simp [choose]

theorem missing_fork_receipts_cannot_authorize_parent_key_reuse (key : Key) (unbacked : List (Candidate Key))
    (missing : ∀ origin ∈ unbacked, origin.presentInFork = false) :
    choose ⟨key, false⟩ unbacked = key := by
  induction unbacked with
  | nil => simp [choose]
  | cons candidate rest ih =>
    have absent := missing candidate (by simp)
    have tail := fun origin inside => missing origin (List.mem_cons_of_mem _ inside)
    cases candidate with
    | mk name present =>
      simp at absent
      subst present
      rw [an_unbacked_origin_does_not_displace_the_next_candidate]
      exact ih tail

structure State (Value : Type) where
  plan : String
  payload : Value
  origins : List String
  result : Option Value

/-- fork_workflow_state validates equal definitions and a supported
    action set before rebuilding the envelope with the new key origins. -/
def restart (source : String) (frame current : State Value) : State Value :=
  { frame with result := none, origins := source :: current.origins }

theorem the_forks_plan_and_payload_are_fixed (source : String) (frame current : State Value) :
    (restart source frame current).plan = frame.plan ∧
      (restart source frame current).payload = frame.payload := by
  simp [restart]

theorem the_parent_result_is_not_part_of_a_new_fork (source : String) (frame current : State Value) :
    (restart source frame current).result = none := rfl

theorem a_fork_of_a_fork_keeps_the_earlier_origins (source ancestor : String) (frame current : State Value) :
    (restart source frame (restart ancestor frame current)).origins = source :: ancestor :: current.origins := rfl

end Smithers.WorkflowNativeFork
