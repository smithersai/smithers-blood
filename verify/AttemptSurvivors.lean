import Std

namespace Smithers.AttemptSurvivors

def isSuccessor (latest next : Nat) : Prop := latest < next ∧ next - latest = 1

theorem extends_iff_successor (latest next : Nat) : isSuccessor latest next ↔ next = latest + 1 := by
  unfold isSuccessor
  omega

def latestFrom (latest : Nat) : List Nat → Nat
  | [] => latest
  | next :: rest =>
    if latest < next ∧ next - latest = 1 then latestFrom next rest else latest

theorem first_gap_stops_scan (latest next : Nat) (rest : List Nat) (gap : next ≠ latest + 1) :
    latestFrom latest (next :: rest) = latest := by
  have stops : ¬ (latest < next ∧ next - latest = 1) :=
    fun admitted => gap ((extends_iff_successor latest next).mp admitted)
  simp [latestFrom, stops]

def consecutiveAfter (latest : Nat) : Nat → List Nat
  | 0 => []
  | count + 1 => (latest + 1) :: consecutiveAfter (latest + 1) count

theorem traverses_every_contiguous_survivor (latest count : Nat) (tail : List Nat) :
    latestFrom latest (consecutiveAfter latest count ++ tail) = latestFrom (latest + count) tail := by
  induction count generalizing latest with
  | zero => simp [consecutiveAfter]
  | succ count ih =>
    have step : latest < latest + 1 ∧ latest + 1 - latest = 1 :=
      (extends_iff_successor latest (latest + 1)).mpr rfl
    simp only [consecutiveAfter, List.cons_append, latestFrom, ite_eq_left step, ih]
    congr 1
    omega

def probe : List (Nat × Nat) → Option (Nat × Nat × Nat)
  | [] => none
  | (first, started) :: rest =>
    if first ≤ 32 then some (first, started, latestFrom first (rest.map Prod.fst)) else none

theorem overpruned_key_restarts (first started : Nat) (rest : List (Nat × Nat)) (past : 32 < first) :
    probe ((first, started) :: rest) = none := by
  simp [probe, Nat.not_le_of_lt past]

theorem retry_origin_uses_earliest_survivor (first started : Nat) (rest : List (Nat × Nat))
    (admitted : first ≤ 32) :
    probe ((first, started) :: rest) = some (first, started, latestFrom first (rest.map Prod.fst)) := by
  simp [probe, admitted]

end Smithers.AttemptSurvivors
