import Std

namespace Smithers.WorkflowRetry

structure Window where
  readyAt : Nat
  expiresAt : Nat

/-- Models retry_window after the policy delay has been rounded up. -/
def window (origin finish delay expiresAt safe : Nat) : Option Window :=
  let readyAt := max origin finish + delay
  if readyAt ≤ expiresAt ∧ readyAt ≤ safe then some { readyAt, expiresAt := min expiresAt safe } else none

theorem scheduled_delay_starts_from_recorded_finish (origin finish delay expiresAt safe : Nat)
    (w : Window) (scheduled : window origin finish delay expiresAt safe = some w) :
    w.readyAt = max origin finish + delay := by
  by_cases fits : max origin finish + delay ≤ expiresAt ∧ max origin finish + delay ≤ safe
  · simp [window, fits] at scheduled
    subst w
    rfl
  · simp [window, fits] at scheduled

theorem scheduled_delay_fits_expiration_and_storage (origin finish delay expiresAt safe : Nat)
    (w : Window) (scheduled : window origin finish delay expiresAt safe = some w) :
    w.readyAt ≤ w.expiresAt ∧ w.expiresAt ≤ safe := by
  by_cases fits : max origin finish + delay ≤ expiresAt ∧ max origin finish + delay ≤ safe
  · simp [window, fits] at scheduled
    subst w
    exact ⟨Nat.le_min.mpr fits, Nat.min_le_right _ _⟩
  · simp [window, fits] at scheduled

inductive Wake where
  | cancelled | expired | ready | waiting
  deriving DecidableEq

/-- Models one pass of await_retry, including cancellation precedence. -/
def wake (w : Window) (wall : Nat) (cancelled : Bool) : Wake :=
  if cancelled then .cancelled
  else if w.expiresAt < wall then .expired
  else if w.readyAt ≤ wall then .ready
  else .waiting

theorem cancelled_never_retries (w : Window) (wall : Nat) : wake w wall true = .cancelled := rfl

theorem after_expiration_never_retries (w : Window) (wall : Nat) (expired : w.expiresAt < wall) :
    wake w wall false = .expired := by
  simp [wake, expired]

theorem before_wake_no_retry (w : Window) (wall : Nat) (early : wall < w.readyAt) :
    wake w wall false ≠ .ready := by
  by_cases expired : w.expiresAt < wall <;> simp [wake, expired, Nat.not_le_of_lt early]

theorem within_window_can_retry (w : Window) (wall : Nat)
    (past : w.readyAt ≤ wall) (live : wall ≤ w.expiresAt) : wake w wall false = .ready := by
  simp [wake, past, Nat.not_lt_of_ge live]

/-- The admission transaction samples the clock again after taking the writer lock. -/
def mayStart (wall : Nat) (deadline : Option Nat) : Prop :=
  match deadline with
  | none => True
  | some latest => wall ≤ latest

theorem writer_delay_cannot_admit_after_deadline (deadline lockedAt : Nat) (expired : deadline < lockedAt) :
    ¬ mayStart lockedAt (some deadline) := by
  exact Nat.not_le_of_lt expired

end Smithers.WorkflowRetry
