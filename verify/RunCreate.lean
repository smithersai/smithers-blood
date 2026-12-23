import Std

namespace Smithers.RunCreate

/-- The revision and per-run change checks performed inside the write transaction. -/
def Publish (sameSource : Bool) (before after marker deleted : Nat) : Prop :=
  sameSource = true ∧ before < after ∧ marker = after ∧ deleted = 0

theorem missing_revision_cannot_publish (sameSource : Bool) (before marker deleted : Nat) :
    ¬Publish sameSource before before marker deleted := by
  intro h
  exact (Nat.lt_irrefl before) h.2.1

theorem published_change_is_live_and_current (h : Publish sameSource before after marker deleted) :
    before < marker ∧ deleted = 0 := by
  obtain ⟨_, increased, equal, live⟩ := h
  exact ⟨equal.symm ▸ increased, live⟩

/-- Failed publication leaves the previously visible SQLite transaction snapshot intact. -/
def observed (previous candidate : α) (committed : Bool) : α :=
  if committed then candidate else previous

theorem cannot_observe_unpublished
    (commitRequiresPublication : committed = true → Publish sameSource before after marker deleted)
    (failed : ¬Publish sameSource before after marker deleted) :
    observed previous candidate committed = previous := by
  cases committed
  · rfl
  · exact False.elim (failed (commitRequiresPublication rfl))

/-- The maxima tested under the writer lock before each successful round insertion. -/
inductive Appended : Nat → Nat → Prop
  | unchanged : Appended n n
  | advance (previous : Appended start last) (admitted : last < candidate) : Appended start candidate

theorem append_monotone (series : Appended start final) : start ≤ final := by
  induction series with
  | unchanged => exact Nat.le_refl _
  | advance _ greater previous => omega

theorem competing_round_cannot_commit_twice
    (applied : Appended won latest) : ¬latest < won := by
  exact Nat.not_lt_of_ge (append_monotone applied)

/-- Model of the partition of 16-bit Unicode escape values in `paired_json_escapes`. -/
def ordinary (unit : Nat) : Prop := unit < 0xd800 ∨ 0xdfff < unit
def high (unit : Nat) : Prop := 0xd800 ≤ unit ∧ unit < 0xdc00
def low (unit : Nat) : Prop := 0xdc00 ≤ unit ∧ unit ≤ 0xdfff

inductive Escapes : List Nat → Prop
  | empty : Escapes []
  | plain (valid : ordinary unit) (rest : Escapes tail) : Escapes (unit :: tail)
  | pair (leading : high first) (following : low second) (rest : Escapes tail) :
      Escapes (first :: second :: tail)

theorem low_cannot_start (isolated : low unit) : ¬Escapes (unit :: tail) := by
  intro accepted
  cases accepted with
  | plain valid _ => simp only [ordinary, low] at valid isolated; omega
  | pair leading _ _ => simp only [high, low] at leading isolated; omega

theorem high_requires_low (leading : high first) (accepted : Escapes (first :: tail)) :
    ∃ second rest, tail = second :: rest ∧ low second := by
  cases accepted with
  | plain valid _ => simp only [ordinary, high] at valid leading; omega
  | pair _ suffix _ => exact ⟨_, _, rfl, suffix⟩

#print axioms missing_revision_cannot_publish
#print axioms published_change_is_live_and_current
#print axioms cannot_observe_unpublished
#print axioms append_monotone
#print axioms competing_round_cannot_commit_twice
#print axioms low_cannot_start
#print axioms high_requires_low

end Smithers.RunCreate
