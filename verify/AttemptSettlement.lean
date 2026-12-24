import Std

namespace Smithers.AttemptSettlement

inductive Result where
  | succeeded (outcome : String)
  | failed (domainError : String)

/-- The representation chosen by settlement_fields, before JSON encoding. -/
def select : Option String → Option String → Option Result
  | some outcome, none => some (.succeeded outcome)
  | none, some error => some (.failed error)
  | _, _ => none

theorem contradictory_results_are_refused (outcome error : String) : select (some outcome) (some error) = none := rfl

theorem failure_owns_the_original_domain_value (error : String) : select none (some error) = some (.failed error) := rfl

structure State where
  running : Bool
  saved : Option Result
  finishedEvent : Option Nat

/-- The write and the verified journal receipt in settle_attempt share a commit. -/
def publish (old : State) (result : Result) (stamp : Nat)
    (owner lease incumbent startReceipt newFinishReceipt committed : Bool) : State :=
  if owner && lease && incumbent && old.running && old.saved.isNone && startReceipt && newFinishReceipt && committed then
    { running := false, saved := some result, finishedEvent := some stamp }
  else old

theorem failed_commit_preserves_running_row (old : State) (result : Result) (stamp : Nat)
    (owner lease incumbent startReceipt finishReceipt : Bool) :
    publish old result stamp owner lease incumbent startReceipt finishReceipt false = old := by
  simp [publish]

theorem missing_start_receipt_preserves_running_row (old : State) (result : Result) (stamp : Nat)
    (owner lease incumbent finishReceipt commit : Bool) :
    publish old result stamp owner lease incumbent false finishReceipt commit = old := by
  simp [publish]

theorem superseded_attempt_is_not_settled (old : State) (result : Result) (stamp : Nat)
    (startReceipt finishReceipt : Bool) :
    publish old result stamp true true false startReceipt finishReceipt true = old := by
  simp [publish]

theorem existing_crossing_result_is_preserved (running : Bool) (saved proposed : Result) (stamp : Nat)
    (fact : Option Nat) :
    let old : State := { running, saved := some saved, finishedEvent := fact }
    publish old proposed stamp true true true true true true = old := by
  simp [publish]

theorem completed_attempt_cannot_be_settled_twice (first second : Result) (stamp later : Nat) :
    let pending : State := { running := true, saved := none, finishedEvent := none }
    let done := publish pending first stamp true true true true true true
    publish done second later true true true true true true = done := rfl

end Smithers.AttemptSettlement
