import Std

namespace Smithers.WorkflowLocalRecovery

inductive Witness where
  | present
  | missing
  | unknown
  deriving DecidableEq

/-- `may_probe_local` admits only a stale lease and a distinct, valid local PID. -/
def mayProbe (sameHost samePid validPid : Bool) (heartbeat now : Nat) : Bool :=
  sameHost && !samePid && validPid && decide (heartbeat < now) && decide (30000 < now - heartbeat)

theorem a_foreign_pid_is_not_probed (samePid validPid : Bool) (heartbeat now : Nat) :
    mayProbe false samePid validPid heartbeat now = false := rfl

theorem the_watchers_pid_is_not_probed (sameHost validPid : Bool) (heartbeat now : Nat) :
    mayProbe sameHost true validPid heartbeat now = false := by
  simp [mayProbe]

theorem an_invalid_pid_is_not_probed (sameHost samePid : Bool) (heartbeat now : Nat) :
    mayProbe sameHost samePid false heartbeat now = false := by
  simp [mayProbe]

theorem equality_at_the_lease_cutoff_is_fresh (heartbeat : Nat) :
    mayProbe true false true heartbeat (heartbeat + 30000) = false := by
  have elapsed : heartbeat + 30000 - heartbeat = 30000 := by omega
  simp [mayProbe, elapsed]

theorem an_owner_from_the_future_is_not_probed (sameHost samePid validPid : Bool) (heartbeat now : Nat)
    (fresh : now ≤ heartbeat) : mayProbe sameHost samePid validPid heartbeat now = false := by
  simp [mayProbe, Nat.not_lt.mpr fresh]

/-- Only the OS absence witness can mint the evidence passed to the ordinary claim. -/
def evidence (admitted : Bool) (witness : Witness) : Bool :=
  admitted && decide (witness = .missing)

theorem an_existing_process_never_yields_death_evidence (admitted : Bool) :
    evidence admitted .present = false := by
  simp [evidence]

theorem an_unknown_process_never_yields_death_evidence (admitted : Bool) :
    evidence admitted .unknown = false := by
  simp [evidence]

theorem a_missing_admitted_pid_yields_death_evidence : evidence true .missing = true := rfl

structure StaleSnapshot where
  owner : Nat
  heartbeat : Nat
  running : Bool
  deriving DecidableEq

/--
`workflow.run` compares the recovery candidate's snapshot with the newly
read row before decoding a terminal result or entering the ordinary claim.
The claim transaction then independently compares against that same snapshot.
-/
def recoveryDrive (expected readNow atCommit : StaleSnapshot) (witnessed : Bool) : Bool :=
  witnessed && expected.running && decide (expected = readNow) && decide (readNow = atCommit)

theorem new_heartbeat_invalidates_prior_liveness (owner heartbeat : Nat) (witnessed : Bool) :
    recoveryDrive ⟨owner, heartbeat, true⟩ ⟨owner, heartbeat + 1, true⟩ ⟨owner, heartbeat + 1, true⟩ witnessed = false := by
  simp [recoveryDrive, StaleSnapshot.mk.injEq]

theorem a_released_run_cannot_be_driven_as_recovery (owner heartbeat : Nat) (witnessed : Bool) :
    recoveryDrive ⟨owner, heartbeat, true⟩ ⟨owner, heartbeat, false⟩ ⟨owner, heartbeat, false⟩ witnessed = false := by
  simp [recoveryDrive]

theorem a_race_after_the_new_read_still_loses_the_claim (owner heartbeat : Nat) (witnessed : Bool) :
    recoveryDrive ⟨owner, heartbeat, true⟩ ⟨owner, heartbeat, true⟩ ⟨owner + 1, heartbeat, true⟩ witnessed = false := by
  simp [recoveryDrive, StaleSnapshot.mk.injEq]

inductive FailedDrive where
  | released
  | quarantined
  | relinquishedElsewhere
  | cleanupFailed
  deriving DecidableEq

inductive DriveCause where
  | unresolvedAttempt
  | invalidResult
  | outputLimit
  | retryable
  deriving DecidableEq

/--
`release_failed_drive` writes an abandonment marker and releases its lease
in one SQL transaction. A concurrent transfer makes that cleanup unnecessary.
`ensure_released` stops the watcher when its cleanup did not commit.
-/
def afterDriveError (stillOwned releaseCommitted : Bool) (cause : DriveCause) : FailedDrive :=
  if !stillOwned then .relinquishedElsewhere
  else if !releaseCommitted then .cleanupFailed
  else match cause with
    | .unresolvedAttempt | .invalidResult | .outputLimit => .quarantined
    | .retryable => .released

def mayKeepWatching (failed : FailedDrive) : Bool :=
  match failed with
  | .cleanupFailed => false
  | .released | .quarantined | .relinquishedElsewhere => true

theorem an_unresolved_drive_leaves_a_quarantined_wait :
    afterDriveError true true .unresolvedAttempt = .quarantined := rfl

theorem an_invalid_result_leaves_a_quarantined_wait :
    afterDriveError true true .invalidResult = .quarantined := rfl

theorem an_oversized_result_leaves_a_quarantined_wait :
    afterDriveError true true .outputLimit = .quarantined := rfl

theorem a_retryable_drive_releases_the_round :
    afterDriveError true true .retryable = .released := rfl

theorem failed_cleanup_of_an_owned_round_stops_the_watcher (cause : DriveCause) :
    mayKeepWatching (afterDriveError true false cause) = false := rfl

theorem cleanup_cannot_claim_the_successors_lease (committed : Bool) (cause : DriveCause) :
    afterDriveError false committed cause = .relinquishedElsewhere := rfl

/-- Automatic recovery supplies an expected suspended or pending status in
`recover_run_claim`, in addition to the exact claimant and grant timestamp
checked by the existing lease transition. -/
inductive ClaimStatus where
  | pending
  | suspended
  | running
  | terminal
  deriving DecidableEq

def recoverUnactivated (current expected : ClaimStatus) (isOwned claimMatches stale missing : Bool) : Bool :=
  decide (current = expected) && decide (current = .pending ∨ current = .suspended) &&
    !isOwned && claimMatches && stale && missing

theorem a_claim_that_activated_cannot_be_cleared (expected : ClaimStatus) (matchClaim stale missing : Bool) :
    recoverUnactivated .running expected true matchClaim stale missing = false := by
  simp [recoverUnactivated]

theorem moving_to_a_different_parked_state_invalidates_the_probe (owned matchClaim stale missing : Bool) :
    recoverUnactivated .suspended .pending owned matchClaim stale missing = false := by
  simp [recoverUnactivated]

theorem a_live_claimant_keeps_the_grant (status expected : ClaimStatus) (owned matchClaim stale : Bool) :
    recoverUnactivated status expected owned matchClaim stale false = false := by
  simp [recoverUnactivated]

theorem a_missing_stale_pending_claim_can_be_released :
    recoverUnactivated .pending .pending false true true true = true := by
  decide

end Smithers.WorkflowLocalRecovery
