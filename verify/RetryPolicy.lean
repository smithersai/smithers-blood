import Std

namespace Smithers.RetryPolicy

def ceiling (maximum : Nat) (expiration elapsed : Option Nat) : Nat :=
  match expiration, elapsed with
  | some limit, some spent => min maximum (limit - spent)
  | _, _ => maximum

def applyHint (bound delay hint : Nat) : Nat := min bound (max delay hint)

theorem hint_cannot_exceed_policy_cap (maximum limit spent delay hint : Nat) :
    applyHint (ceiling maximum (some limit) (some spent)) delay hint ≤ maximum := by
  change min (min maximum (limit - spent)) (max delay hint) ≤ maximum
  omega

theorem hint_cannot_exceed_remaining_time (maximum limit spent delay hint : Nat) :
    applyHint (ceiling maximum (some limit) (some spent)) delay hint ≤ limit - spent := by
  change min (min maximum (limit - spent)) (max delay hint) ≤ limit - spent
  omega

theorem hint_cannot_reduce_admitted_delay (bound delay hint : Nat) (admitted : delay ≤ bound) :
    delay ≤ applyHint bound delay hint := by
  unfold applyHint
  omega

theorem elapsed_at_or_after_deadline_has_zero_ceiling (maximum limit spent : Nat) (expired : limit ≤ spent) :
    ceiling maximum (some limit) (some spent) = 0 := by
  change min maximum (limit - spent) = 0
  omega

inductive Decision where
  | nonRetryable | exhausted | expired | retry
  deriving DecidableEq

/-- Classification order in decide after decoding a valid elapsed timestamp. -/
def decide (blocked : Bool) (bounded : Option Nat) (hasExpiration : Bool) (unbounded : Option Nat) : Decision :=
  if blocked then .nonRetryable
  else if bounded.isSome then .retry
  else if hasExpiration && unbounded.isSome then .expired
  else .exhausted

theorem terminal_integrity_verdict_wins (bounded unbounded : Option Nat) (expiration : Bool) :
    decide true bounded expiration unbounded = .nonRetryable := rfl

theorem zero_delay_remains_retry (expiration : Bool) (unbounded : Option Nat) :
    decide false (some 0) expiration unbounded = .retry := rfl

theorem expiry_requires_policy_would_otherwise_retry (expiration : Bool) (unbounded : Option Nat) :
    decide false none expiration unbounded = .expired ↔ expiration = true ∧ unbounded.isSome = true := by
  cases expiration <;> cases unbounded <;> simp [decide]

end Smithers.RetryPolicy
