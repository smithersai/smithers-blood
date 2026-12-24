import Std

namespace Smithers.WorkflowNextWake

inductive Phase where
  | terminal
  | invalid
  | claimed (stamp : Nat)
  | owned (stamp : Nat)
  | immediate
  | parked
  deriving DecidableEq

/-- Mirrors `wake_phase`. The ownership metadata decoder establishes the
required heartbeat on running rows before the wake projection. -/
def phase (terminal pending running cancelled : Bool) (claim heartbeat : Option Nat) : Phase :=
  if terminal then .terminal else
    match claim with
    | some stamp => .claimed stamp
    | none =>
      if running then
        match heartbeat with
        | some stamp => .owned stamp
        | none => .invalid
      else if pending || cancelled then .immediate else .parked

theorem terminal_rows_have_priority (pending running cancelled : Bool) (claim heartbeat : Option Nat) :
    phase true pending running cancelled claim heartbeat = .terminal := rfl

theorem a_claim_precedes_the_status_and_cancellation (pending running cancelled : Bool)
    (claim : Nat) (heartbeat : Option Nat) :
    phase false pending running cancelled (some claim) heartbeat = .claimed claim := rfl

theorem a_running_owner_precedes_cancellation (pending : Bool) (heartbeat : Nat) :
    phase false pending true true none (some heartbeat) = .owned heartbeat := rfl

theorem a_cancelled_wait_requires_a_host_check :
    phase false false false true none none = .immediate := rfl

def maxSafe : Nat := 9007199254740991

def leaseWake (now recorded : Nat) : Nat := max now (min (recorded + 30000) maxSafe)

theorem lease_wake_is_never_in_the_past (now recorded : Nat) :
    now ≤ leaseWake now recorded := Nat.le_max_left _ _

theorem lease_wake_stays_in_the_safe_epoch (now recorded : Nat) (valid : now ≤ maxSafe) :
    leaseWake now recorded ≤ maxSafe := by
  exact Nat.max_le.mpr ⟨valid, Nat.min_le_right _ _⟩

/-- Mirrors `pending_wake` under a SQLite read snapshot. The SQL query
supplies the existence of an unconsumed reply and the earliest pending clock. -/
def parkedWake (quarantined released hasReply : Bool) (firstClock : Option Nat) (now : Nat) : Option Nat :=
  if quarantined then none
  else if released || hasReply then some now
  else firstClock.map (max now)

theorem quarantine_disables_automatic_wake (released reply : Bool) (clock : Option Nat) (now : Nat) :
    parkedWake true released reply clock now = none := rfl

theorem recorded_approval_is_immediately_due (clock : Option Nat) (now : Nat) :
    parkedWake false false true clock now = some now := rfl

theorem recorded_future_clock_retains_its_due_time (now due : Nat) (future : now ≤ due) :
    parkedWake false false false (some due) now = some due := by
  simp [parkedWake, Nat.max_eq_right future]

theorem overdue_clock_wakes_now (now due : Nat) (past : due ≤ now) :
    parkedWake false false false (some due) now = some now := by
  simp [parkedWake, Nat.max_eq_left past]

/-- `native_approval_wake` reads only completions before the persisted
deadline. A completion at or after it cannot make a future clock ready. -/
theorem late_approval_leaves_the_original_deadline (now due received : Nat)
    (future : now ≤ due) (late : due ≤ received) :
    parkedWake false false (decide (received < due)) (some due) now = some due := by
  simp [parkedWake, Nat.not_lt.mpr late, Nat.max_eq_right future]

end Smithers.WorkflowNextWake
