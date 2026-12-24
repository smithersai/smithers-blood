import Std

namespace Smithers.CodeModeAuthorization

inductive Authorization where
  | granted | denied | approvalRequired | unavailable
  deriving DecidableEq

inductive Dispatch where
  | lookup | recordDenial | park | retry | replay
  deriving DecidableEq

/-- The host checks durable lookup before obtaining a fresh authorization.
    The handler only reads the bound database after a live authorization and
    before its remaining budget is exhausted. -/
def dispatch (recorded : Bool) (authorization : Authorization) (readBudget : Bool) : Dispatch :=
  if recorded then .replay
  else if !readBudget then .retry
  else match authorization with
    | .granted => .lookup
    | .denied => .recordDenial
    | .approvalRequired => .park
    | .unavailable => .retry

theorem a_fresh_lookup_needs_an_authorization (recorded budget : Bool) (authorization : Authorization) :
    dispatch recorded authorization budget = .lookup ↔
      recorded = false ∧ budget = true ∧ authorization = .granted := by
  cases recorded <;> cases budget <;> cases authorization <;> simp [dispatch]

theorem approval_parks_without_settling_call :
    dispatch false .approvalRequired true = .park := rfl

theorem first_committed_reply_replays_across_policy_changes (authorization : Authorization) (budget : Bool) :
    dispatch true authorization budget = .replay := rfl

/-- Deadline predicate used before opening the read snapshot. -/
def available (minimum start now budget : Nat) : Prop :=
  start ≤ now ∧ now - start ≤ budget ∧ minimum ≤ budget - (now - start)

theorem sufficient_budget_preserves_deadline (minimum start now budget : Nat)
    (guard : available minimum start now budget) : now + minimum ≤ start + budget := by
  rcases guard with ⟨forward, elapsed, reserved⟩
  omega

theorem exhausted_time_never_opens_snapshot (minimum start now budget : Nat)
    (expired : start + budget < now) : ¬available minimum start now budget := by
  intro guard
  have within := sufficient_budget_preserves_deadline minimum start now budget guard
  omega

/-- The immutable receipt stores all request coordinates and the digest of
    the prepared policy. Only the in-process layer constructs the receipt. -/
structure Request where
  name : String
  chain : String
  link : Nat
  ordinal : Nat
  claims : List String
  deriving DecidableEq

def sameCall (expected actual : Request) (expectedPolicy actualPolicy : String) : Bool :=
  decide (expected = actual ∧ expectedPolicy = actualPolicy)

theorem receipt_cannot_move_to_a_different_call (expected actual : Request) (left right : String)
    (different : expected ≠ actual) : sameCall expected actual left right = false := by
  simp [sameCall, different]

theorem receipt_cannot_move_to_a_new_policy (expected actual : Request) (left right : String)
    (different : left ≠ right) : sameCall expected actual left right = false := by
  simp [sameCall, different]

end Smithers.CodeModeAuthorization
