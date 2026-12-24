import Std

namespace Smithers.FlowRound

def maxOrdinal : Nat := 9007199254740991

def advance (source : Nat) (budget : Option Nat) : Option Nat :=
  if source ≥ maxOrdinal then none
  else match budget with
  | none => some (source + 1)
  | some maxRounds => if source + 1 < maxRounds ∧ maxRounds ≤ maxOrdinal then some (source + 1) else none

theorem safe_terminal_ordinal_cannot_advance : advance maxOrdinal none = none := by
  simp [advance]

theorem one_round_budget_refuses_first_handoff : advance 0 (some 1) = none := by
  decide

theorem accepted_handoff_advances_once (source target : Nat) (budget : Option Nat)
    (accepted : advance source budget = some target) : target = source + 1 ∧ target ≤ maxOrdinal := by
  by_cases terminal : source ≥ maxOrdinal
  · simp [advance, terminal] at accepted
  · cases budget with
    | none => simp [advance, terminal] at accepted; omega
    | some maximum =>
      by_cases admitted : source + 1 < maximum ∧ maximum ≤ maxOrdinal
      · simp [advance, terminal, admitted] at accepted; omega
      · simp [advance, terminal, admitted] at accepted

theorem accepted_bounded_handoff_is_strictly_below_cap (source maximum target : Nat)
    (accepted : advance source (some maximum) = some target) : target < maximum := by
  by_cases terminal : source ≥ maxOrdinal
  · simp [advance, terminal] at accepted
  · by_cases admitted : source + 1 < maximum ∧ maximum ≤ maxOrdinal
    · simp [advance, terminal, admitted] at accepted; omega
    · simp [advance, terminal, admitted] at accepted

end Smithers.FlowRound
