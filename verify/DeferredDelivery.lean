import Std

namespace Smithers.DeferredDelivery

inductive Status where
  | pending
  | running
  | suspended
  | completed
  | failed
  | cancelled
  deriving DecidableEq

/-- The status predicate in `can_deliver`, after loading the addressed run. -/
def active : Status → Bool
  | .pending | .running | .suspended => true
  | .completed | .failed | .cancelled => false

def permits (status : Status) (event exact cancelled : Bool) : Bool :=
  active status && event && exact && !cancelled

theorem wrong_token_refused (status : Status) (event cancelled : Bool) :
    permits status event false cancelled = false := by
  simp [permits]

theorem missing_event_wait_refused (status : Status) (exact cancelled : Bool) :
    permits status false exact cancelled = false := by
  simp [permits]

theorem requested_cancellation_refused (status : Status) (event exact : Bool) :
    permits status event exact true = false := by
  simp [permits]

theorem completed_run_refused (event exact cancelled : Bool) :
    permits .completed event exact cancelled = false := rfl

/--
The writer transaction in `deliver` represents a row and its completion
record as one committed value. `recorded` is whether the journal insert and
commit succeeded, under SQLite's all-or-nothing writer transaction.
-/
def commit (permitted recorded : Bool) (prior : Option Nat) (candidate : Nat) : Option Nat :=
  if permitted && recorded then prior.or (some candidate) else prior

theorem refused_delivery_preserves_prior (recorded : Bool) (prior : Option Nat) (candidate : Nat) :
    commit false recorded prior candidate = prior := rfl

theorem failed_journal_preserves_prior (permitted : Bool) (prior : Option Nat) (candidate : Nat) :
    commit permitted false prior candidate = prior := by
  simp [commit]

theorem first_delivery_becomes_durable (candidate : Nat) :
    commit true true none candidate = some candidate := rfl

theorem a_later_delivery_preserves_the_winner (permitted recorded : Bool) (first later : Nat) :
    commit permitted recorded (some first) later = some first := by
  cases permitted <;> cases recorded <;> rfl

end Smithers.DeferredDelivery
