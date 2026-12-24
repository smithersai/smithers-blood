import Std

namespace Smithers.RunTransition

inductive CancelGuard where
  | allow
  | absent
  | present

def cancellationAdmitted (guard : CancelGuard) (requested : Option Nat) : Bool :=
  match guard with
  | .allow => true
  | .absent => requested.isNone
  | .present => requested.isSome

theorem cancellation_at_zero_is_present :
    cancellationAdmitted .absent (some 0) = false ∧ cancellationAdmitted .present (some 0) = true := by
  decide

/-- Mirrors the outcome ordering in `transition_run` after the transaction is open. -/
inductive Outcome where
  | notFound
  | fenceLost
  | guardFailed
  | transitioned
  deriving DecidableEq

def decideTransition (row lease mirror : Bool) (cancel : CancelGuard) (request : Option Nat)
    (restore : Bool) (stored proposed : String) : Outcome :=
  if !row then .notFound
  else if !lease || !mirror then .fenceLost
  else if !cancellationAdmitted cancel request || (restore && stored != proposed) then .guardFailed
  else .transitioned

theorem missing_run_wins_over_fence (lease mirror : Bool) (cancel : CancelGuard)
    (request : Option Nat) (restore : Bool) (stored proposed : String) :
    decideTransition false lease mirror cancel request restore stored proposed = .notFound := rfl

theorem stale_lease_precedes_guards (mirror : Bool) (cancel : CancelGuard)
    (request : Option Nat) (restore : Bool) (stored proposed : String) :
    decideTransition true false mirror cancel request restore stored proposed = .fenceLost := rfl

theorem restore_requires_byte_equality (cancel : CancelGuard) (request : Option Nat)
    (stored proposed : String)
    (outcome : decideTransition true true true cancel request true stored proposed = .transitioned) :
    stored = proposed := by
  by_cases equal : stored = proposed
  · exact equal
  · simp [decideTransition, equal] at outcome

structure State where
  owner : Option Nat
  claimant : Option Nat
  facts : Nat

/-- The mirrored fences and all companion events share the writer's COMMIT. -/
def publishRelease (state : State) (leftRunning committed : Bool) : State :=
  if leftRunning && committed then
    ⟨none, none, state.facts + 1 + (if state.claimant.isSome then 1 else 0)⟩
  else state

theorem running_transition_preserves_lease (state : State) (committed : Bool) :
    publishRelease state false committed = state := rfl

theorem failure_of_either_record_preserves_both_fences (state : State) (leftRunning : Bool) :
    publishRelease state leftRunning false = state := by
  simp [publishRelease]

theorem terminal_release_clears_both_fences_and_records_both_releases (owner claimant facts : Nat) :
    publishRelease ⟨some owner, some claimant, facts⟩ true true = ⟨none, none, facts + 2⟩ := by
  simp [publishRelease]

end Smithers.RunTransition
