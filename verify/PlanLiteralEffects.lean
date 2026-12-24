import Std
import Init.Omega

namespace Smithers.PlanLiteralEffects

def foldByte (byte : Nat) : Nat :=
  if byte = 92 then 47 else if 97 ≤ byte ∧ byte ≤ 122 then byte - 32 else byte

/-- normalize_path only folds ASCII letters and converts the separator. A second
    fold therefore preserves the exact key used in writer_index. -/
theorem folding_is_idempotent (byte : Nat) : foldByte (foldByte byte) = foldByte byte := by
  by_cases slash : byte = 92
  · simp [foldByte, slash]
  · by_cases lower : 97 ≤ byte ∧ byte ≤ 122
    · have noSlash : byte - 32 ≠ 92 := by omega
      simp [foldByte, slash, lower, noSlash] <;> omega
    · simp [foldByte, slash, lower]

theorem separator_alias_has_one_folded_key : foldByte 92 = foldByte 47 := rfl

inductive Strategy where
  | serialize | lane | fail
  deriving DecidableEq

/-- analyze_writers resolves the same ordering of the two declarations as the
    declared plan compiler. -/
def strategy (left right : Strategy) : Strategy :=
  if left = .fail ∨ right = .fail then .fail
  else if left = .lane ∨ right = .lane then .lane else .serialize

theorem pair_strategy_is_symmetric (left right : Strategy) : strategy left right = strategy right left := by
  cases left <;> cases right <;> decide

theorem failure_preference_cannot_be_relaxed (other : Strategy) : strategy .fail other = .fail := by
  simp [strategy]

/-- old a b means that a transitively depends on b before add_effect_edge.
    Adding a → b can only make new paths of the form x … a → b … y.
    A node may coincide with one endpoint of the added edge. -/
def afterEdge (old : Nat → Nat → Prop) (a b x y : Nat) : Prop :=
  old x y ∨ (x = a ∨ old x a) ∧ (b = y ∨ old b y)

theorem the_checked_ordering_edge_cannot_create_a_cycle
    (old : Nat → Nat → Prop) (a b x : Nat)
    (acyclic : ∀ n, ¬ old n n) (trans : ∀ m n p, old m n → old n p → old m p)
    (separate : a ≠ b) (noReverse : ¬ old b a) : ¬ afterEdge old a b x x := by
  intro path
  rcases path with original | ⟨left, right⟩
  · exact acyclic x original
  · rcases left with hx | left <;> rcases right with hy | right
    · exact separate (hx.symm.trans hy.symm)
    · exact noReverse (hx ▸ right)
    · exact noReverse (hy ▸ left)
    · exact noReverse (trans b x a right left)

/-- The earlier member receives a pair annotation only within the current
    generation. An append leaves the older member's record intact. -/
def noteEarlier (start index : Nat) (old pair : List Nat) : List Nat :=
  if index < start then old else old ++ pair

theorem later_generation_cannot_change_the_older_member
    (start ordinal : Nat) (old pair : List Nat) (frozen : ordinal < start) :
    noteEarlier start ordinal old pair = old := by
  simp [noteEarlier, frozen]

end Smithers.PlanLiteralEffects
