import Std

namespace Smithers.AgentModelAttempt

inductive Outcome where
  | issued | rejected | accepted (source : Nat)
  deriving DecidableEq

structure Attempt where
  number : Nat
  fingerprint : Nat
  deadline : Nat
  outcome : Outcome
  deriving DecidableEq

/-- This model represents digest equality classes as natural numbers and
    assumes the clock supplies comparable epoch times. A committed issued row
    is the token that allows its creator to contact the provider. -/
def admitted (latest : Option Attempt) (number now : Nat) : Prop :=
  match latest with
  | none => number = 0
  | some old => number = old.number + 1 ∧ (
      old.outcome = .rejected ∨ (old.outcome = .issued ∧ old.deadline ≤ now))

instance (latest : Option Attempt) (number now : Nat) : Decidable (admitted latest number now) := by
  cases latest <;> unfold admitted <;> infer_instance

def issue (latest : Option Attempt) (request : Attempt) (now : Nat) (committed : Bool) : Option Attempt :=
  if committed = true ∧ admitted latest request.number now then some { request with outcome := .issued } else latest

theorem initial_marker_starts_at_zero (request : Attempt) (now : Nat) (h : request.number ≠ 0) :
    issue none request now true = none := by simp [issue, admitted, h]

theorem failure_to_commit_never_issues (latest : Option Attempt) (request : Attempt) (now : Nat) :
    issue latest request now false = latest := by simp [issue]

theorem no_gaps_in_attempt_numbers (old : Attempt) (number now : Nat) (h : admitted (some old) number now) :
    number = old.number + 1 := h.1

theorem live_lease_fences_the_next_attempt (old : Attempt) (number now : Nat)
    (issued : old.outcome = .issued) (live : now < old.deadline) : ¬ admitted (some old) number now := by
  simp [admitted, issued, Nat.not_le_of_gt live]

theorem lease_deadline_is_available_to_the_next_attempt (old : Attempt) (issued : old.outcome = .issued) :
    admitted (some old) (old.number + 1) old.deadline := by simp [admitted, issued]

theorem rejected_attempt_allows_the_next_number (old : Attempt) (now : Nat) (rejected : old.outcome = .rejected) :
    admitted (some old) (old.number + 1) now := by simp [admitted, rejected]

theorem accepted_attempt_fences_every_replacement (old : Attempt) (source number now : Nat)
    (accepted : old.outcome = .accepted source) : ¬ admitted (some old) number now := by simp [admitted, accepted]

theorem duplicate_does_not_receive_another_issue_token (old : Attempt) (now : Nat) :
    ¬ admitted (some old) old.number now := by simp [admitted]

/-- `record_model_attempt` compares the latest number and fingerprint in its
    writer transaction. Previously recorded evidence survives a loser. -/
def record (current : Attempt) (number fingerprint : Nat) (outcome : Outcome) (committed : Bool) : Attempt :=
  if current.outcome = .issued ∧ current.number = number ∧ current.fingerprint = fingerprint ∧ committed = true
  then { current with outcome }
  else current

theorem a_late_response_cannot_overwrite_the_replacement (current : Attempt) (number fingerprint : Nat)
    (outcome : Outcome) (h : current.number ≠ number) : record current number fingerprint outcome true = current := by
  simp [record, h]

theorem a_different_request_cannot_record_the_response (current : Attempt) (number fingerprint : Nat)
    (outcome : Outcome) (h : current.fingerprint ≠ fingerprint) : record current number fingerprint outcome true = current := by
  simp [record, h]

theorem an_uncommitted_observation_cannot_authorize_a_cell (current : Attempt) (number fingerprint : Nat)
    (outcome : Outcome) : record current number fingerprint outcome false = current := by simp [record]

theorem an_existing_observation_is_immutable (current : Attempt) (number fingerprint : Nat) (outcome : Outcome)
    (h : current.outcome ≠ .issued) : record current number fingerprint outcome true = current := by simp [record, h]

def permitsCell (latest : Option Attempt) (source : Nat) : Prop :=
  latest = none ∨ ∃ observed, latest = some observed ∧ observed.outcome = .accepted source

theorem no_unsettled_provider_result_can_enter_the_sandbox (attempt : Attempt) (source : Nat)
    (h : attempt.outcome = .issued) : ¬ permitsCell (some attempt) source := by simp [permitsCell, h]

theorem the_rejected_result_does_not_authorize_a_cell (attempt : Attempt) (source : Nat)
    (h : attempt.outcome = .rejected) : ¬ permitsCell (some attempt) source := by simp [permitsCell, h]

theorem only_the_recorded_source_can_enter_the_sandbox (attempt : Attempt) (source expected : Nat)
    (h : attempt.outcome = .accepted expected) : permitsCell (some attempt) source ↔ expected = source := by
  simp [permitsCell, h]

theorem legacy_frames_keep_their_existing_admission (source : Nat) : permitsCell none source := Or.inl rfl

end Smithers.AgentModelAttempt
