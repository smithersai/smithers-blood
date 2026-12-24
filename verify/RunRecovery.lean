import Std

namespace Smithers.RunRecovery

structure Owner where
  host : String
  pid : Nat
  nonce : String
  deriving DecidableEq

inductive EvidenceKind where
  | sameHostPidDead
  | crossHostUnreachableStale
  | leaseExpired
  deriving DecidableEq

structure Evidence where
  expectedOwner : Owner
  checkedAt : Nat
  kind : EvidenceKind

def hostMatches (owner observer : Owner) : EvidenceKind → Prop
  | .sameHostPidDead => owner.host = observer.host
  | .crossHostUnreachableStale => owner.host ≠ observer.host
  | .leaseExpired => True

/-- The owner tuple, observation instant and host rules in evidence_matches. -/
def evidenceMatches (owner observer : Owner) (now : Nat) (evidence : Evidence) : Prop :=
  evidence.expectedOwner = owner ∧ evidence.checkedAt = now ∧ hostMatches owner observer evidence.kind

def provesDeath (owner observer : Owner) (now : Nat) (evidence : Evidence) : Prop :=
  evidenceMatches owner observer now evidence ∧ evidence.kind = .sameHostPidDead ∧ owner.pid ≠ observer.pid

theorem different_incarnation_refuses_evidence (owner observer : Owner) (now : Nat) (evidence : Evidence)
    (changed : evidence.expectedOwner ≠ owner) : ¬evidenceMatches owner observer now evidence := by
  exact fun matched => changed matched.1

theorem different_clock_reading_refuses_evidence (owner observer : Owner) (now : Nat) (evidence : Evidence)
    (changed : evidence.checkedAt ≠ now) : ¬evidenceMatches owner observer now evidence := by
  exact fun matched => changed matched.2.1

theorem same_host_death_requires_another_pid (owner observer : Owner) (now : Nat) (evidence : Evidence)
    (proofOfDeath : provesDeath owner observer now evidence) :
    owner.host = observer.host ∧ owner.pid ≠ observer.pid := by
  have hostRule := proofOfDeath.1.2.2
  rw [proofOfDeath.2.1] at hostRule
  exact ⟨hostRule, proofOfDeath.2.2⟩

def isStale (stamp now : Nat) : Prop := stamp + 30000 < now

theorem stale_iff_signed_cutoff (stamp now : Nat) :
    isStale stamp now ↔ (stamp : Int) < (now : Int) - 30000 := by
  unfold isStale
  omega

/-- The run row and strategy both use the observation cutoff. A valid local
death observation can waive the time test in both places. -/
def maySteal (owner observer : Owner) (now rowStamp leaseStamp : Nat) (evidence : Evidence) : Prop :=
  evidenceMatches owner observer now evidence ∧
  ((isStale rowStamp now ∧ isStale leaseStamp now) ∨ provesDeath owner observer now evidence)

theorem fresh_strategy_lease_refuses_time_only_takeover (owner observer : Owner)
    (now rowStamp leaseStamp : Nat) (evidence : Evidence)
    (fresh : ¬isStale leaseStamp now) (noDeath : ¬provesDeath owner observer now evidence) :
    ¬maySteal owner observer now rowStamp leaseStamp evidence := by
  intro admitted
  rcases admitted.2 with stale | dead
  · exact fresh stale.2
  · exact noDeath dead

structure Claim where
  claimant : Owner
  grant : Nat
  deriving DecidableEq

structure Mirrors where
  owner : Option Owner
  rowClaim : Option Claim
  leaseClaim : Option Claim

def mayRecover (state : Mirrors) (claim : Claim) (observer : Owner) (now : Nat) (evidence : Evidence) : Prop :=
  evidenceMatches claim.claimant observer now evidence ∧ state.rowClaim = some claim ∧
  state.leaseClaim = some claim ∧ isStale claim.grant now

theorem recovery_needs_even_a_dead_claim_to_be_stale (state : Mirrors) (claim : Claim)
    (observer : Owner) (now : Nat) (evidence : Evidence)
    (allowed : mayRecover state claim observer now evidence) : isStale claim.grant now :=
  allowed.2.2.2

theorem changed_strategy_claim_cannot_be_recovered (state : Mirrors) (claim : Claim)
    (observer : Owner) (now : Nat) (evidence : Evidence) (mismatch : state.leaseClaim ≠ some claim) :
    ¬mayRecover state claim observer now evidence := by
  exact fun allowed => mismatch allowed.2.2.1

def recover (state : Mirrors) : Mirrors := { state with rowClaim := none, leaseClaim := none }

theorem recovering_claim_preserves_current_owner (state : Mirrors) :
    (recover state).owner = state.owner := rfl

inductive Fact where
  | released
  | stolen
  | claimed
  | activated

/-- Atomic visibility of claim_and_own_run, including its companion facts. -/
def publishTakeover (state : Mirrors) (next : Owner) (prelude : List Fact)
    (activated recorded committed : Bool) : Mirrors × List Fact :=
  if activated && recorded && committed then
    (⟨some next, none, none⟩, prelude ++ [.activated])
  else
    (state, [])

theorem lost_grant_leaves_both_mirrors_and_journal_unchanged (state : Mirrors) (next : Owner)
    (prelude : List Fact) (recorded committed : Bool) :
    publishTakeover state next prelude false recorded committed = (state, []) := rfl

theorem refused_journal_leaves_both_mirrors_and_journal_unchanged (state : Mirrors) (next : Owner)
    (prelude : List Fact) (committed : Bool) :
    publishTakeover state next prelude true false committed = (state, []) := rfl

theorem committed_takeover_records_stolen_before_activated (state : Mirrors) (next : Owner) :
    publishTakeover state next [.stolen] true true true = (⟨some next, none, none⟩, [.stolen, .activated]) := rfl

end Smithers.RunRecovery
