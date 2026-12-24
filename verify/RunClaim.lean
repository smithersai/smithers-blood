import Std

namespace Smithers.RunClaim

/-- The subtraction is reached only when the recorded heartbeat precedes now. -/
def fresh (stamp now : Nat) : Prop := now ≤ stamp ∨ now - stamp ≤ 30000

theorem fresh_iff_signed_cutoff (stamp now : Nat) :
    fresh stamp now ↔ (now : Int) - 30000 ≤ (stamp : Int) := by
  unfold fresh
  omega

structure Fence where
  host : String
  pid : Nat
  nonce : String
  grant : Nat
  deriving DecidableEq

/-- The two claim copies observed under the same SQLite writer transaction. -/
structure State where
  leaseClaim : Option Fence
  rowClaim : Option Fence
  owner : Option Fence

inductive Fact where
  | claimed
  | activated
  | released

abbrev Mutation := State × Option Fact

def proposeClaim (state : State) (expected : Bool) (claimant : Fence) : Mutation :=
  if expected && state.leaseClaim.isNone && state.rowClaim.isNone && state.owner.isNone then
    ({ state with leaseClaim := some claimant, rowClaim := some claimant }, some .claimed)
  else
    (state, none)

def proposeActivate (state : State) (expected : Bool) (claimant : Fence) : Mutation :=
  if state.rowClaim = some claimant then
    if expected then
      if state.leaseClaim = some claimant then
        (⟨none, none, some claimant⟩, some .activated)
      else
        ({ state with rowClaim := none }, none)
    else
      let lease := if state.leaseClaim = some claimant then none else state.leaseClaim
      ({ state with leaseClaim := lease, rowClaim := none }, some .released)
  else
    (state, none)

/-- Row, lease and fact become visible together at COMMIT. -/
def publish (state : State) (proposed : Mutation) (commit : Bool) : Mutation :=
  if commit then proposed else (state, none)

theorem first_claim_reserves_both_copies (claimant : Fence) :
    proposeClaim ⟨none, none, none⟩ true claimant = (⟨some claimant, some claimant, none⟩, some .claimed) := rfl

theorem competing_claim_keeps_existing_grant (first other : Fence) :
    proposeClaim ⟨some first, some first, none⟩ true other = (⟨some first, some first, none⟩, none) := rfl

theorem wrong_grant_cannot_activate (state : State) (expected : Bool) (claimant : Fence)
    (wrong : state.rowClaim ≠ some claimant) :
    proposeActivate state expected claimant = (state, none) := by
  simp [proposeActivate, wrong]

theorem matching_copies_promote_one_claim (claimant : Fence) (owner : Option Fence) :
    proposeActivate ⟨some claimant, some claimant, owner⟩ true claimant =
      (⟨none, none, some claimant⟩, some .activated) := by
  simp [proposeActivate]

theorem changed_snapshot_keeps_owner_and_releases_only_the_matched_claim (claimant : Fence)
    (owner : Option Fence) :
    proposeActivate ⟨some claimant, some claimant, owner⟩ false claimant =
      (⟨none, none, owner⟩, some .released) := by
  simp [proposeActivate]

theorem strategy_loss_only_clears_mirror (claimant : Fence) (lease owner : Option Fence)
    (lost : lease ≠ some claimant) :
    proposeActivate ⟨lease, some claimant, owner⟩ true claimant = (⟨lease, none, owner⟩, none) := by
  simp [proposeActivate, lost]

theorem failed_publication_preserves_state_and_hides_fact (state : State) (proposed : Mutation) :
    publish state proposed false = (state, none) := rfl

end Smithers.RunClaim
