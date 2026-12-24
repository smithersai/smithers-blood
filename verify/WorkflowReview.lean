import Std

namespace Smithers.WorkflowReview

inductive Outcome where
  | answered (value : Nat)
  | timedOut
  deriving DecidableEq

/-- `resolve_review` reads the settled race and exact deferred in the
writer transaction. A clock starts once for the entire question. -/
def decideRace (recorded : Option Outcome) (answer : Option Nat) (deadlineDue : Bool) : Option Outcome :=
  recorded.orElse fun _ =>
    (answer.map Outcome.answered).orElse fun _ =>
      if deadlineDue then some .timedOut else none

theorem race_replay_is_immutable (recorded : Outcome) (answer : Option Nat) (deadlineDue : Bool) :
    decideRace (some recorded) answer deadlineDue = some recorded := rfl

theorem an_admitted_answer_beats_an_unrecorded_clock (answer : Nat) (deadlineDue : Bool) :
    decideRace none (some answer) deadlineDue = some (.answered answer) := rfl

theorem an_open_question_parks_before_its_clock :
    decideRace none none false = none := rfl

theorem an_unanswered_due_question_times_out :
    decideRace none none true = some .timedOut := rfl

def deadline (recorded : Option Nat) (now duration : Nat) : Nat :=
  recorded.getD (now + duration)

theorem reasking_uses_the_first_deadline (first now duration : Nat) :
    deadline (some first) now duration = first := rfl

def nextAttempt (attempt maximum : Nat) (validAnswer : Bool) : Option Nat :=
  if !validAnswer && attempt < maximum then some (attempt + 1) else none

theorem an_accepted_answer_never_reasks (attempt maximum : Nat) :
    nextAttempt attempt maximum true = none := rfl

theorem a_rejection_changes_only_the_current_attempt (attempt maximum : Nat)
    (budget : attempt < maximum) :
    nextAttempt attempt maximum false = some (attempt + 1) ∧ attempt + 1 ≤ maximum := by
  simpa [nextAttempt, budget] using Nat.succ_le_of_lt budget

theorem exhausted_attempts_never_open_a_new_token (attempt maximum : Nat)
    (exhausted : maximum ≤ attempt) :
    nextAttempt attempt maximum false = none := by
  simp [nextAttempt, Nat.not_lt.mpr exhausted]

inductive Terminal where
  | keepWaiting
  | accept
  | reject
  | timedOut
  | cancel
  deriving DecidableEq

/-- The fence and cancel paths in `await_review` own the SQL outcome before
the question can consume a completion or persist a new annotation. -/
def transition (held cancelled : Bool) (decision : Terminal) : Option Terminal :=
  if !held then none else if cancelled then some .cancel else some decision

theorem a_fenced_worker_cannot_move_the_approval (cancelled : Bool) (decision : Terminal) :
    transition false cancelled decision = none := rfl

theorem cancellation_beats_a_committed_answer (decision : Terminal) :
    transition true true decision = some .cancel := rfl

structure Receipt where
  consumed : Bool
  rejected : Bool
  deriving DecidableEq

def rejectionTransaction (before : Receipt) (commit : Bool) : Receipt :=
  if commit then ⟨true, true⟩ else before

theorem rejection_failure_preserves_replay (before : Receipt) :
    rejectionTransaction before false = before := rfl

theorem rejection_commit_couples_consumption_and_receipt (before : Receipt) :
    rejectionTransaction before true = ⟨true, true⟩ := rfl

/-- Both the answer writer and the review reader use the persisted deadline
as a strict cutoff. The reader applies it to the completion's own timestamp. -/
def timely (deadline : Option Nat) (completedAt : Nat) : Bool :=
  match deadline with
  | none => true
  | some cutoff => decide (completedAt < cutoff)

theorem exact_deadline_is_too_late (deadline : Nat) :
    timely (some deadline) deadline = false := by
  simp [timely]

theorem a_late_external_completion_does_not_win (completedAt deadline : Nat)
    (late : deadline ≤ completedAt) (value : Nat) :
    decideRace none (if timely (some deadline) completedAt then some value else none) true =
      some .timedOut := by
  simp [timely, Nat.not_lt.mpr late, decideRace]

structure Verdict where
  digest : Nat
  reason : Option Nat
  deriving DecidableEq

/-- `review_verdict` restores the immutable record on a matching answer
digest. A missing record and consumed answer is inconsistent. -/
def verdict (previous : Option Verdict) (digest : Nat) (consumed : Bool) (validated : Option Nat) :
    Option Verdict :=
  match previous with
  | some stored => if stored.digest == digest then some stored else none
  | none => if consumed then none else some ⟨digest, validated⟩

theorem verdict_replay_ignores_a_later_validator (digest : Nat) (oldReason newReason : Option Nat) :
    verdict (some ⟨digest, oldReason⟩) digest true newReason = some ⟨digest, oldReason⟩ := by
  simp [verdict]

theorem verdict_cannot_apply_to_a_changed_answer (saved actual : Nat) (reason : Option Nat)
    (changed : saved ≠ actual) :
    verdict (some ⟨saved, reason⟩) actual true none = none := by
  simp [verdict, changed]

theorem consumed_answer_without_a_verdict_cannot_be_reinterpreted (digest : Nat) (reason : Option Nat) :
    verdict none digest true reason = none := rfl

end Smithers.WorkflowReview
