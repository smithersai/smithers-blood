import Std

namespace Smithers.ControlHealth

/-- Candidate dominance in newer_probe uses the first component before the sequence tie. -/
def newer (evidence sequence priorEvidence priorSequence : Nat) : Bool :=
  decide (priorEvidence < evidence) || (decide (evidence = priorEvidence) && decide (priorSequence < sequence))

theorem older_evidence_cannot_win_a_sequence_tie (evidence sequence priorEvidence priorSequence : Nat)
    (older : evidence < priorEvidence) :
    newer evidence sequence priorEvidence priorSequence = false := by
  simp [newer, Nat.not_lt.mpr (Nat.le_of_lt older), Nat.ne_of_lt older]

theorem newer_evidence_wins_independent_of_sequence (evidence sequence priorEvidence priorSequence : Nat)
    (fresh : priorEvidence < evidence) :
    newer evidence sequence priorEvidence priorSequence = true := by
  simp [newer, fresh]

theorem exact_evidence_uses_the_journal_sequence (evidence sequence priorSequence : Nat) :
    newer evidence sequence evidence priorSequence = decide (priorSequence < sequence) := by
  simp [newer]

/-- A probe's identity and authorization come from different values. This model
    supplies the identity checks and report availability as separate predicates. -/
def fresh (subject owner state ok report : Bool) (observed expires now currentEvidence evidence : Nat) : Bool :=
  subject && owner && state && ok && report && decide (observed ≤ now) &&
    decide (now < expires) && decide (currentEvidence ≤ evidence)

theorem other_owner_never_establishes_activity (subject state ok report : Bool)
    (observed expires now currentEvidence evidence : Nat) :
    fresh subject false state ok report observed expires now currentEvidence evidence = false := by
  simp [fresh]

theorem expiration_is_exclusive (subject owner state ok report : Bool)
    (observed expires currentEvidence evidence : Nat) :
    fresh subject owner state ok report observed expires expires currentEvidence evidence = false := by
  simp [fresh]

theorem stale_evidence_cannot_be_refreshed_by_time (subject owner state ok report : Bool)
    (observed expires now currentEvidence evidence : Nat) (old : evidence < currentEvidence) :
    fresh subject owner state ok report observed expires now currentEvidence evidence = false := by
  simp [fresh, Nat.not_le.mpr old]

theorem future_observation_is_not_fresh (subject owner state ok report : Bool)
    (observed expires now currentEvidence evidence : Nat) (future : now < observed) :
    fresh subject owner state ok report observed expires now currentEvidence evidence = false := by
  simp [fresh, Nat.not_le.mpr future]

/-- Activity in rollup is read only when lifecycle, waits, and freshness permit it. -/
def readsActivity (terminal approval released waiting isFresh : Bool) : Bool :=
  !terminal && !approval && !released && !waiting && isFresh

theorem terminal_status_suppresses_activity (approval released waiting isFresh : Bool) :
    readsActivity true approval released waiting isFresh = false := rfl

theorem approval_suppresses_activity (terminal released waiting isFresh : Bool) :
    readsActivity terminal true released waiting isFresh = false := by
  simp [readsActivity]

theorem released_work_suppresses_activity (terminal approval waiting isFresh : Bool) :
    readsActivity terminal approval true waiting isFresh = false := by
  simp [readsActivity]

theorem explicit_wait_suppresses_activity (terminal approval released isFresh : Bool) :
    readsActivity terminal approval released true isFresh = false := by
  simp [readsActivity]

theorem unknown_freshness_suppresses_activity (terminal approval released waiting : Bool) :
    readsActivity terminal approval released waiting false = false := by
  simp [readsActivity]

end Smithers.ControlHealth
