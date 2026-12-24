import Std

namespace Smithers.ControlStatus

/-- status_from_entries updates the execution evidence cursor for same-run
    events outside the monitor and notification bookkeeping classes. -/
def progress (prior sequence : Nat) (sameRun bookkeeping : Bool) : Nat :=
  if sameRun && !bookkeeping then max prior sequence else prior

theorem observer_event_cannot_advance_execution (prior sequence : Nat) (sameRun : Bool) :
    progress prior sequence sameRun true = prior := by
  simp [progress]

theorem foreign_run_cannot_advance_execution (prior sequence : Nat) (bookkeeping : Bool) :
    progress prior sequence false bookkeeping = prior := rfl

theorem current_execution_advances_to_the_larger_cursor (prior sequence : Nat) :
    progress prior sequence true false = max prior sequence := rfl

theorem evidence_cursor_never_moves_back (prior sequence : Nat) (sameRun bookkeeping : Bool) :
    prior ≤ progress prior sequence sameRun bookkeeping := by
  unfold progress
  split
  · exact Nat.le_max_left _ _
  · exact Nat.le_refl prior

inductive BaseHealth where
  | healthy
  | failing
  | awaitingHuman
  | runawayLoop
  deriving DecidableEq

/-- monitor_health is the pinned gateway's zero-stall-beat fallback. -/
def fallback (failed terminal approval waiting : Bool) (round : Nat) (attemptFailed : Bool) : BaseHealth :=
  if failed then .failing
  else if terminal then .healthy
  else if approval then .awaitingHuman
  else if waiting then .healthy
  else if round ≥ 32 then .runawayLoop
  else if attemptFailed then .failing
  else .healthy

theorem failure_of_the_run_is_authoritative (terminal approval waiting : Bool) (round : Nat) (attempt : Bool) :
    fallback true terminal approval waiting round attempt = .failing := rfl

theorem approval_has_precedence_over_failed_attempts (waiting : Bool) (round : Nat) (attempt : Bool) :
    fallback false false true waiting round attempt = .awaitingHuman := rfl

theorem declared_wait_precedes_runaway_detection (round : Nat) (attempt : Bool) :
    fallback false false false true round attempt = .healthy := rfl

theorem runaway_detection_has_precedence_over_an_attempt_failure (round : Nat) (past : 32 ≤ round) :
    fallback false false false false round true = .runawayLoop := by
  simp [fallback, past]

end Smithers.ControlStatus
