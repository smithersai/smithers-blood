import Std

namespace Smithers.HumanTaskApproval

structure Admission where
  active : Bool
  sameFlow : Bool
  exactToken : Bool
  approvalWait : Bool
  cancelled : Bool
  validQuestion : Bool
  allowedPrincipal : Bool

/-- `parked_question` and `allowed_to_answer` read these facts under the
same SQLite writer lock. An event signal has its own distinct reason. -/
def admitted (facts : Admission) : Bool :=
  facts.active && facts.sameFlow && facts.exactToken && facts.approvalWait &&
  !facts.cancelled && facts.validQuestion && facts.allowedPrincipal

theorem stale_or_substituted_token_refused (facts : Admission) :
    admitted { facts with exactToken := false } = false := by
  simp [admitted]

theorem event_cannot_use_the_approval_path (facts : Admission) :
    admitted { facts with approvalWait := false } = false := by
  simp [admitted]

theorem unauthorized_principal_refused (facts : Admission) :
    admitted { facts with allowedPrincipal := false } = false := by
  simp [admitted]

theorem cancellation_takes_precedence (facts : Admission) :
    admitted { facts with cancelled := true } = false := by
  simp [admitted]

theorem malformed_annotation_refused (facts : Admission) :
    admitted { facts with validQuestion := false } = false := by
  simp [admitted]

theorem mismatched_flow_refused (facts : Admission) :
    admitted { facts with sameFlow := false } = false := by
  simp [admitted]

structure Completion where
  value : Option Nat
  hasJournal : Bool
  deriving DecidableEq

/-- `append_completion` stages the value and its digest-only receipt,
which are published together by SQLite's commit. -/
def answer (facts : Admission) (before : Completion) (proposed : Nat) (commit : Bool) : Completion :=
  if admitted facts && before.value.isNone && commit then ⟨some proposed, true⟩ else before

theorem existing_answer_survives_retries (facts : Admission) (first second : Nat)
    (hasJournal committed : Bool) :
    answer facts ⟨some first, hasJournal⟩ second committed = ⟨some first, hasJournal⟩ := by
  simp [answer]

theorem failed_journal_transaction_publishes_neither_fact (facts : Admission) (value : Nat) :
    answer facts ⟨none, false⟩ value false = ⟨none, false⟩ := by
  simp [answer]

theorem committed_first_answer_has_its_receipt (facts : Admission) (value : Nat) (allowed : admitted facts = true) :
    answer facts ⟨none, false⟩ value true = ⟨some value, true⟩ := by
  simp [answer, allowed]

theorem unauthorized_attempt_cannot_publish (facts : Admission) (first : Completion) (second : Nat)
    (committed : Bool) :
    answer { facts with allowedPrincipal := false } first second committed = first := by
  simp [answer, unauthorized_principal_refused]

end Smithers.HumanTaskApproval
