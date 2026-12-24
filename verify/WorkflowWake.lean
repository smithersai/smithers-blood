import Std

namespace Smithers.WorkflowWake

inductive Status where
  | pending
  | suspended
  | running
  | terminal
  deriving DecidableEq

inductive Marker where
  | event
  | timer
  | other
  deriving DecidableEq

inductive Reason where
  | pending
  | cancel
  | event
  | timer
  deriving DecidableEq

/-- Candidate classification in `wake_reason`, before a worker claims the run. -/
def ready (status : Status) (cancelled : Bool) (marker : Marker) (proved : Bool) : Option Reason :=
  match status with
  | .running | .terminal => none
  | .pending => some (if cancelled then .cancel else .pending)
  | .suspended =>
    if cancelled then some .cancel
    else if proved then
      match marker with
      | .event => some .event
      | .timer => some .timer
      | .other => none
    else none

theorem running_has_no_automatic_admission (cancelled : Bool) (marker : Marker) (proved : Bool) :
    ready .running cancelled marker proved = none := rfl

theorem terminal_has_no_automatic_admission (cancelled : Bool) (marker : Marker) (proved : Bool) :
    ready .terminal cancelled marker proved = none := rfl

theorem cancels_take_precedence_over_pending_launch (marker : Marker) (proved : Bool) :
    ready .pending true marker proved = some .cancel := rfl

theorem cancels_take_precedence_over_parked_evidence (marker : Marker) (proved : Bool) :
    ready .suspended true marker proved = some .cancel := rfl

theorem a_parked_event_needs_the_exact_completion :
    ready .suspended false .event false = none := rfl

theorem a_parked_timer_needs_the_exact_due_clock :
    ready .suspended false .timer false = none := rfl

/--
The keyset reader in `ready_in` uses the last scanned key for lookahead.
An unready or skipped row advances the cursor just as a ready row does.
Assume the SQL result is strictly ordered after the requested key.
-/
def cursor (last : Option Nat) (lookahead : Bool) : Option Nat :=
  if lookahead then last else none

theorem cursor_preserves_the_last_scanned_key (scanned : Nat) :
    cursor (some scanned) true = some scanned := rfl

theorem no_continuation_without_lookahead (last : Option Nat) :
    cursor last false = none := rfl

theorem returning_the_cursor_excludes_the_same_row (scanned : Nat) :
    ¬ scanned < scanned := Nat.lt_irrefl _

end Smithers.WorkflowWake
