import Std

namespace Smithers.WorkflowSubmission

structure Identity where
  flow : String
  key : String
  parent : Option String
  payload : Option String
  deriving DecidableEq

structure Stored where
  identity : Identity
  claimed : Bool
  revisions : Nat
  deriving DecidableEq

inductive Result where
  | success (record : Stored)
  | conflict
  deriving DecidableEq

/-- The first successful RunStore create inserts a pending record. An existing
    row is compared with the submitted plan, parent and payload and is returned without
    modifying ownership, including after another worker wins a create race. -/
def submit (requested : Identity) (existing : Option Stored) : Result :=
  match existing with
  | none => .success ⟨requested, false, 1⟩
  | some stored => if stored.identity = requested then .success stored else .conflict

theorem a_new_submission_has_no_claim (plan : Identity) :
    submit plan none = .success ⟨plan, false, 1⟩ := rfl

theorem an_equal_resubmission_cannot_change_claim_or_revision (record : Stored) :
    submit record.identity (some record) = .success record := by
  simp [submit]

theorem concurrent_same_plan_converges_after_first_insert (plan : Identity) :
    submit plan (some ⟨plan, false, 1⟩) = submit plan none := by
  simp [submit]

theorem another_plan_cannot_replace_reserved_execution (record : Stored) (plan : Identity)
    (different : record.identity ≠ plan) : submit plan (some record) = .conflict := by
  simp [submit, different]

theorem another_parent_conflicts_even_if_flow_and_plan_match (record : Stored) (parent : Option String)
    (changed : record.identity.parent ≠ parent) :
    submit { record.identity with parent } (some record) = .conflict := by
  apply another_plan_cannot_replace_reserved_execution
  intro identical
  exact changed (congrArg Identity.parent identical)


theorem another_payload_conflicts_even_if_parent_and_plan_match (record : Stored) (payload : Option String)
    (changed : record.identity.payload ≠ payload) :
    submit { record.identity with payload } (some record) = .conflict := by
  apply another_plan_cannot_replace_reserved_execution
  intro identical
  exact changed (congrArg Identity.payload identical)

theorem null_payload_and_missing_payload_differ (identity : Identity) :
    { identity with payload := some "null" } ≠ { identity with payload := none } := by
  intro identical
  have impossible := congrArg Identity.payload identical
  cases impossible

/-- The state replacement in workflow.transition carries the admitted identity
    into the result document. The ownership store protects this replacement. -/
def terminalDocument (record : Stored) (result : String) : Identity × String :=
  (record.identity, result)

theorem terminal_document_preserves_payload (record : Stored) (result : String) :
    (terminalDocument record result).1.payload = record.identity.payload := rfl

end Smithers.WorkflowSubmission
