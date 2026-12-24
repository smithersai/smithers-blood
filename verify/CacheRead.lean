import Std

namespace Smithers.CacheRead

/-- A provenance lookup consults the head only when the exact ledger row is absent. -/
def choose {α : Type} (ledger head : Option α) : Option α := ledger.or head

def fresh (recorded now age : Nat) : Bool := decide (now - recorded ≤ age)

def lookup (ledger head : Option Nat) (now age : Nat) : Option Nat :=
  (choose ledger head).filter (fun recorded => fresh recorded now age)

theorem present_ledger_controls_result (recorded : Nat) (head : Option Nat) (now age : Nat) :
    lookup (some recorded) head now age = (some recorded).filter (fun stamp => fresh stamp now age) := rfl

theorem expired_ledger_never_reads_head (recorded : Nat) (head : Option Nat) (now age : Nat)
    (stale : age < now - recorded) : lookup (some recorded) head now age = none := by
  simp [lookup, choose, fresh]
  omega

theorem missing_ledger_reads_head (head : Option Nat) (now age : Nat) :
    lookup none head now age = head.filter (fun recorded => fresh recorded now age) := rfl

theorem window_uses_inclusive_signed_floor (recorded now age : Nat) :
    fresh recorded now age = true ↔ (Int.ofNat now) - (Int.ofNat age) ≤ (Int.ofNat recorded) := by
  simp [fresh]
  omega

end Smithers.CacheRead
