import Std

namespace Smithers.WorkflowSpawnLineage

/-- ChildSpawnJournal publishes the child's original coordinates in the
    parent's journal. A separate child journal is detached for rewind even
    while the parent's workflow waits on its settlement. -/
structure Spawn where
  parent : String
  child : String
  detached : Bool
  deriving DecidableEq

def spawn (parent child : String) : Spawn := ⟨parent, child, true⟩

theorem journal_evidence_names_the_exact_child (parent child : String) :
    (spawn parent child).child = child := rfl

theorem journal_evidence_preserves_the_parent_stream (parent child : String) :
    (spawn parent child).parent = parent := rfl

theorem a_separate_child_journal_is_detached_for_rewind (parent child : String) :
    (spawn parent child).detached = true := rfl

/-- The write transaction contains child rows, receipts, the parent park,
    and the new journal facts. Existing receipts short-circuit publication. -/
structure Evidence where
  children : List String
  receipts : List String
  journal : List Spawn
  parked : Bool
  deriving DecidableEq

def add (parent child : String) (prior : Evidence) : Evidence :=
  if child ∈ prior.receipts then prior
  else ⟨child :: prior.children, child :: prior.receipts, spawn parent child :: prior.journal, true⟩

def appear (prior staged : Evidence) (committed : Bool) : Evidence :=
  if committed then staged else prior

theorem an_existing_receipt_refuses_a_second_spawn_fact (parent child : String) (prior : Evidence)
    (seen : child ∈ prior.receipts) : add parent child prior = prior := by
  simp [add, seen]

theorem a_new_child_and_its_fact_appear_at_the_same_commit (parent child : String) (prior : Evidence)
    (unseen : child ∉ prior.receipts) :
    let next := appear prior (add parent child prior) true
    child ∈ next.children ∧ child ∈ next.receipts ∧ spawn parent child ∈ next.journal ∧ next.parked = true := by
  simp [appear, add, unseen]

theorem a_failed_lineage_publication_cannot_leave_admitted_children (prior staged : Evidence) :
    appear prior staged false = prior := rfl

theorem repeating_a_committed_admission_cannot_append_more_journal_facts
    (parent child : String) (prior : Evidence) :
    add parent child (add parent child prior) = add parent child prior := by
  by_cases seen : child ∈ prior.receipts <;> simp [add, seen]

end Smithers.WorkflowSpawnLineage
