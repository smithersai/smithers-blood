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

/--
The claim transaction already checks exact owner and lease state. Even a
genuine absence witness may apply only to the owner tuple it was minted for.
-/
def admittedClaim (witnessed sameOwner observedSnapshot : Bool) : Bool :=
  witnessed && sameOwner && observedSnapshot

theorem a_changed_owner_cannot_use_prior_evidence (witnessed snapshot : Bool) :
    admittedClaim witnessed false snapshot = false := by
  simp [admittedClaim]

end Smithers.WorkflowLocalRecovery
