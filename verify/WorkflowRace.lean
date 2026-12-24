import Std
import Init.Omega

namespace Smithers.WorkflowRace

inductive Outcome where
  | success | typedFailure | fatal
  deriving DecidableEq

/-- The first decisive prefix in RaceDecision.Workflow. An observation comes
    from a terminal_revision committed by run_store.transition_run. SQLite
    serializes writers and gives each terminal transition a new revision. -/
def firstDeciding (race : Bool) (width target successes failures : Nat) :
    List Outcome → Option Outcome
  | [] => none
  | .fatal :: _ => some .fatal
  | .success :: rest =>
      if race || successes + 1 ≥ target then some .success
      else firstDeciding race width target (successes + 1) failures rest
  | .typedFailure :: rest =>
      if race || failures + 1 > width - target then some .typedFailure
      else firstDeciding race width target successes (failures + 1) rest

theorem race_decides_on_first_terminal_outcome (head : Outcome) (rest : List Outcome) (width target : Nat) :
    firstDeciding true width target 0 0 (head :: rest) = some head := by
  cases head <;> rfl

theorem single_success_threshold_is_any (rest : List Outcome) (width failures : Nat) :
    firstDeciding false width 1 0 failures (.success :: rest) = some .success := by
  simp [firstDeciding]

theorem failure_threshold_makes_quorum_impossible (width target failures : Nat)
    (positive : target > 0) (within : target ≤ width) (impossible : failures + 1 > width - target) :
    width - (failures + 1) < target := by omega

theorem quorum_waits_if_threshold_still_reachable (width target successes failures : Nat)
    (enough : failures + 1 ≤ width - target) :
    firstDeciding false width target successes failures [.typedFailure] = none := by
  simp [firstDeciding, Nat.not_lt.mpr enough]

theorem quorum_closes_on_the_failure_that_exhausts_capacity
    (width target successes failures : Nat) (rest : List Outcome)
    (impossible : failures + 1 > width - target) :
    firstDeciding false width target successes failures (.typedFailure :: rest) = some .typedFailure := by
  simp [firstDeciding, impossible]

theorem fatal_never_counts_toward_quorum (rest : List Outcome) (width target successes failures : Nat) :
    firstDeciding false width target successes failures (.fatal :: rest) = some .fatal := rfl

theorem extending_a_decisive_prefix_preserves_the_verdict
    (race : Bool) (width target successes failures : Nat) (initial later : List Outcome) (result : Outcome)
    (decided : firstDeciding race width target successes failures initial = some result) :
    firstDeciding race width target successes failures (initial ++ later) = some result := by
  induction initial generalizing successes failures with
  | nil => simp [firstDeciding] at decided
  | cons head rest ih =>
      cases head with
      | fatal => simpa [firstDeciding] using decided
      | success =>
          simp only [firstDeciding, List.cons_append] at decided ⊢
          split at decided
          next yes => simpa [yes] using decided
          next no => simpa [no] using ih (successes + 1) failures decided
      | typedFailure =>
          simp only [firstDeciding, List.cons_append] at decided ⊢
          split at decided
          next yes => simpa [yes] using decided
          next no => simpa [no] using ih successes (failures + 1) decided

/-- persist_race writes the durable verdict and all losing cancellation
    requests in one SQLite transaction. The Boolean abstracts its outcome. -/
structure Publication where
  verdict : Option Outcome
  losersCancelled : Bool
  deriving DecidableEq

def publish (prior : Publication) (result : Outcome) (committed : Bool) : Publication :=
  if committed then ⟨some result, true⟩ else prior

theorem rollback_exposes_neither_verdict_nor_cancellation (prior : Publication) (result : Outcome) :
    publish prior result false = prior := rfl

theorem committed_verdict_preserves_loser_cancellation (prior : Publication) (result : Outcome) :
    publish prior result true = ⟨some result, true⟩ := rfl

/-- await_race prefers the persisted result even if subsequent observations
    differ, including deletion of the original terminal run. -/
def resume (record : Publication) (observed : Option Outcome) : Option Outcome :=
  record.verdict.or observed

theorem retention_does_not_require_the_winning_child (prior : Publication) (result : Outcome)
    (later : Option Outcome) : resume (publish prior result true) later = some result := rfl

end Smithers.WorkflowRace
