import Std

namespace Smithers.WorkflowTimer

structure Clock where
  due : Nat
  ended : Option Nat := none
  deferred : Bool := false
  consumed : Bool := false
  deriving DecidableEq

/-- Existing clocks take precedence over a new relative deadline in `await_timer`. -/
def arm (old : Option Clock) (now proposed : Nat) : Option Clock :=
  old.or (if now < proposed then some {due := proposed} else none)

theorem immediate_deadline_needs_no_clock (now proposed : Nat) (elapsed : proposed ≤ now) :
    arm none now proposed = none := by
  simp [arm, Nat.not_lt.mpr elapsed]

theorem a_clock_keeps_the_original_deadline (clock : Clock) (now proposed : Nat) :
    arm (some clock) now proposed = some clock := rfl

theorem future_deadline_arms_once (now proposed : Nat) (future : now < proposed) :
    arm none now proposed = some {due := proposed} := by
  simp [arm, future]

/--
The SQL transaction in `fire_clock` and `await_timer` publishes firing,
completion, and consumption together when the clock reaches its cutoff.
An earlier completion stamp keeps its original value.
-/
def fire (clock : Clock) (now : Nat) (committed : Bool) : Clock :=
  if committed && decide (clock.due ≤ now) then
    {clock with ended := clock.ended.or (some now), deferred := true, consumed := true}
  else clock

theorem firing_before_deadline_does_not_change_state (clock : Clock) (now : Nat)
    (early : now < clock.due) (committed : Bool) : fire clock now committed = clock := by
  simp [fire, Nat.not_le.mpr early]

theorem a_failed_journal_write_aborts_the_firing (clock : Clock) (now : Nat) :
    fire clock now false = clock := rfl

theorem at_cutoff_firing_publishes_all_three_facts (deadline : Nat) :
    fire {due := deadline} deadline true =
      {due := deadline, ended := some deadline, deferred := true, consumed := true} := by
  simp [fire]

theorem a_second_firing_preserves_the_first_stamp (due first now : Nat) :
    fire {due, ended := some first, deferred := true, consumed := true} now true =
      {due, ended := some first, deferred := true, consumed := true} := by
  unfold fire
  split <;> rfl

/-- The terminal transition in `close_run_timer` closes a pending clock without a wake. -/
def abandon (clock : Clock) (now : Nat) : Clock :=
  {clock with ended := clock.ended.or (some now)}

theorem cancellation_closes_without_a_deferred (due now : Nat) :
    abandon {due} now = {due, ended := some now} := rfl

theorem cancellation_keeps_a_prior_completion (due first now : Nat) :
    abandon {due, ended := some first, deferred := true, consumed := true} now =
      {due, ended := some first, deferred := true, consumed := true} := rfl

end Smithers.WorkflowTimer
