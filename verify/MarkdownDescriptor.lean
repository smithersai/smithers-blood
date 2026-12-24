import Std

namespace Smithers.MarkdownDescriptor

/-- The integer loop in `scaled_duration` holds the processed nanoseconds
    as a millisecond quotient and a nanosecond residue. The model uses Nat
    and assumes the caller has checked ASCII digits and a supported unit. -/
def nanosPerMilli : Nat := 1000000

def integerStep (millis residue digit scale : Nat) : Nat × Nat :=
  let step := residue * 10 + digit * scale
  (millis * 10 + step / nanosPerMilli, step % nanosPerMilli)

theorem integer_step_preserves_scaled_value (millis residue digit scale : Nat) :
    let (whole, rest) := integerStep millis residue digit scale
    whole * nanosPerMilli + rest = (millis * nanosPerMilli + residue) * 10 + digit * scale := by
  simp only [integerStep, nanosPerMilli]
  have h := Nat.mod_add_div (residue * 10 + digit * scale) 1000000
  omega

theorem integer_residue_stays_below_one_millisecond (millis residue digit scale : Nat) :
    (integerStep millis residue digit scale).2 < nanosPerMilli :=
  Nat.mod_lt _ (by decide)

theorem digit_product_fits_machine_word (digit scale : Nat)
    (isDigit : digit ≤ 9) (isUnit : scale ≤ 604800000000000) :
    digit * scale ≤ 5443200000000000 := by
  exact Nat.mul_le_mul isDigit isUnit

theorem checked_integer_loop_cannot_overflow_u64 (millis residue digit scale : Nat)
    (isSafe : millis ≤ 9007199254740991) (isResidue : residue < nanosPerMilli)
    (isDigit : digit ≤ 9) (isUnit : scale ≤ 604800000000000) :
    residue * 10 + digit * scale < 18446744073709551616 ∧
    (integerStep millis residue digit scale).1 < 18446744073709551616 := by
  have prod := digit_product_fits_machine_word digit scale isDigit isUnit
  simp only [nanosPerMilli] at isResidue
  simp only [integerStep, nanosPerMilli]
  omega

/-- The fractional loop reads decimal digits from right to left. Its final
    remainder is the nearest-nanosecond tie decision in `scaled_duration`. -/
def fractionStep (fraction digit scale : Nat) : Nat × Nat :=
  let step := digit * scale + fraction
  (step / 10, step % 10)

theorem fractional_step_preserves_quotient_and_remainder (fraction digit scale : Nat) :
    let (whole, rest) := fractionStep fraction digit scale
    whole * 10 + rest = digit * scale + fraction ∧ rest < 10 := by
  simp only [fractionStep]
  have h := Nat.mod_add_div (digit * scale + fraction) 10
  omega

theorem fractional_loop_fits_machine_word (fraction digit scale : Nat)
    (isFraction : fraction ≤ scale) (isDigit : digit ≤ 9) (isUnit : scale ≤ 604800000000000) :
    digit * scale + fraction < 18446744073709551616 := by
  have prod := digit_product_fits_machine_word digit scale isDigit isUnit
  omega

def roundedNano (fraction rest : Nat) : Nat :=
  fraction + if rest ≥ 5 then 1 else 0

theorem exact_half_nano_rounds_up (fraction : Nat) :
    roundedNano fraction 5 = fraction + 1 := rfl

theorem less_than_half_nano_rounds_down (fraction rest : Nat) (belowHalf : rest < 5) :
    roundedNano fraction rest = fraction := by simp [roundedNano, Nat.not_le_of_gt belowHalf]

/-- `describe_markdown` returns before publishing a descriptor when explicit
    limit projection fails. An absent declaration has already validated by
    construction. A valid sandbox overrides the separately decoded placement. -/
inductive Placement
  | client | local | sandbox | remote
  deriving DecidableEq

def admit (sandboxValid budgetValid deadlineValid wantsSandbox : Bool)
    (placement : Option Placement) : Option (Option Placement) :=
  if sandboxValid && budgetValid && deadlineValid then
    some (if wantsSandbox then some .sandbox else placement)
  else none

theorem invalid_sandbox_refuses (budgetValid deadlineValid requested : Bool) (placement : Option Placement) :
    admit false budgetValid deadlineValid requested placement = none := rfl

theorem invalid_budget_refuses (sandboxValid deadlineValid requested : Bool) (placement : Option Placement) :
    admit sandboxValid false deadlineValid requested placement = none := by
  simp [admit]

theorem invalid_deadline_refuses (sandboxValid budgetValid requested : Bool) (placement : Option Placement) :
    admit sandboxValid budgetValid false requested placement = none := by
  simp [admit]

theorem an_admitted_sandbox_has_sandbox_placement (sandboxValid budgetValid deadlineValid : Bool)
    (placement result : Option Placement)
    (accepted : admit sandboxValid budgetValid deadlineValid true placement = some result) :
    result = some .sandbox := by
  cases sandboxValid <;> cases budgetValid <;> cases deadlineValid <;> simp_all [admit]

/-- `markdown_authority` only interprets omission as all for a caller
    that grants that default and whose provenance indicates no pack. -/
def omittedAuthority (allowByDefault pack : Bool) : List String :=
  if allowByDefault && !pack then ["*"] else []

theorem an_undeclared_pack_has_no_authority (allowByDefault : Bool) :
    omittedAuthority allowByDefault true = [] := by simp [omittedAuthority]

theorem an_undeclared_default_denial_has_no_authority (pack : Bool) :
    omittedAuthority false pack = [] := rfl

end Smithers.MarkdownDescriptor
