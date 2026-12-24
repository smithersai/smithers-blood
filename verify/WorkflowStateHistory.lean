import Std

namespace Smithers.WorkflowStateHistory

structure Decision (Value : Type) where
  status : String
  state : Option Value
  reason : Option String

/-- Only a state unchanged by journal redaction is supplied to the
    state history fold. A suppressed state is an explicit JSON null
    with a reason, so an older decision cannot appear to be current. -/
def project (status : String) (value : Value) (safe fits : Bool) : Decision Value :=
  if !fits then ⟨status, none, some "entry_limit"⟩
  else if safe then ⟨status, some value, none⟩
  else ⟨status, none, some "redacted"⟩

theorem unmodified_state_is_recorded_exactly (status : String) (value : Value) :
    project status value true true = ⟨status, some value, none⟩ := rfl

theorem a_redacted_decision_never_contains_the_original_state (status : String) (first second : Value) :
    project status first false true = project status second false true := rfl

theorem an_oversize_decision_does_not_publish_partial_state (status : String) (value : Value) (redaction : Bool) :
    (project status value redaction false).state = none := rfl

def applyDecision (current : Option Value) (decisionState : Option (Option Value)) : Option Value :=
  decisionState.getD current

theorem a_suppressed_decision_clears_the_older_state (past : Option Value) :
    applyDecision past (some none) = none := rfl

theorem bookkeeping_does_not_clear_historical_state (past : Option Value) :
    applyDecision past none = past := rfl

/-- create_row_in and transition_run stage both the run mutation and the
    journal decision in one SQLite transaction. The caller publishes no
    revision or durable record when either mutation fails. -/
def publish (prior proposed : Value × List (Decision Value)) (stateWritten journalWritten : Bool) :
    Value × List (Decision Value) :=
  if stateWritten && journalWritten then proposed else prior

theorem a_failed_journal_insertion_rolls_back_the_run (prior proposed : Value × List (Decision Value))
    (stateWritten : Bool) : publish prior proposed stateWritten false = prior := by
  simp [publish]

theorem both_durable_mutations_commit_together (prior proposed : Value × List (Decision Value)) :
    publish prior proposed true true = proposed := rfl

end Smithers.WorkflowStateHistory
