import Std

namespace Smithers.KeyIdentity

/-- The ordinal comparison in order puts earlier equal-name members first. -/
def newest (seen : Nat) : List Nat → Nat
  | [] => seen
  | next :: rest => newest next rest

theorem newest_is_last_equal_name_member (seen : Nat) (later : List Nat) :
    newest seen later = later.getLastD seen := by
  induction later generalizing seen with
  | nil => rfl
  | cons head tail ih =>
    cases tail with
    | nil => rfl
    | cons next rest =>
      calc
        newest seen (head :: next :: rest) = newest head (next :: rest) := rfl
        _ = (next :: rest).getLastD head := ih head
        _ = (head :: next :: rest).getLastD seen := by simp [List.getLastD]

def charge (budget : Nat) : Option Nat :=
  if budget = 0 then none else some (budget - 1)

theorem exhausted_object_cannot_charge_another_value : charge 0 = none := rfl

theorem successful_charge_consumes_exactly_one (budget remaining : Nat)
    (charged : charge budget = some remaining) : budget = remaining + 1 := by
  by_cases empty : budget = 0
  · simp [charge, empty] at charged
  · simp [charge, empty] at charged
    omega

/-- Fields after their length delimiter in frame, expressed in UTF-16 units. -/
theorem framed_name_ignores_suffix (name suffix : List UInt16) :
    (name ++ suffix).take name.length = name := by
  simp

theorem framed_suffix_starts_after_name (name suffix : List UInt16) :
    (name ++ suffix).drop name.length = suffix := by
  simp

theorem same_framed_length_and_body_pins_name (first second a b : List UInt16)
    (lengths : first.length = second.length) (bodies : first ++ a = second ++ b) : first = second := by
  calc
    first = (first ++ a).take first.length := (framed_name_ignores_suffix first a).symm
    _ = (second ++ b).take second.length := by rw [bodies, lengths]
    _ = second := framed_name_ignores_suffix second b

end Smithers.KeyIdentity
