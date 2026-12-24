import Std

namespace Smithers.PersistedPlan

/-- The ordered-prefix check in verify binds each dependency to a key from a
    node that has already passed verification. A stored edge index never
    supplies this relation. -/
inductive Reaches (edge : Nat → Nat → Prop) : Nat → Nat → Prop where
  | direct (p : edge source target) : Reaches edge source target
  | through (one : edge source next) (rest : Reaches edge next target) : Reaches edge source target

theorem verified_references_only_reach_earlier_ordinals (edge : Nat → Nat → Prop)
    (earlier : ∀ a b, edge a b → b < a) (a b : Nat) (path : Reaches edge a b) : b < a := by
  induction path with
  | direct step => exact earlier _ _ step
  | through step _ ih => exact Nat.lt_trans ih (earlier _ _ step)

theorem verified_prefix_cannot_contain_a_cycle (edge : Nat → Nat → Prop)
    (earlier : ∀ a b, edge a b → b < a) (a : Nat) : ¬ Reaches edge a a := by
  intro path
  exact (Nat.lt_irrefl a) (verified_references_only_reach_earlier_ordinals edge earlier a a path)

structure NodeIdentity where
  ordinal : Nat
  generation : Nat
  id : String
  kind : String
  key : String
  deriving DecidableEq

/-- read_plan_node also compares the redundant SQL identity columns with the
    authoritative JSON record. The immutable snapshot is furnished by one
    SQLite SELECT, including all fields of the plan envelope. -/
def rowAgrees (stored decoded : NodeIdentity) : Bool := decide (stored = decoded)

theorem accepted_row_has_the_decoded_key (stored decoded : NodeIdentity)
    (accepted : rowAgrees stored decoded = true) : stored.key = decoded.key := by
  have same : stored = decoded := of_decide_eq_true accepted
  exact congrArg NodeIdentity.key same

theorem an_ordinal_disagreement_refuses_the_row (stored decoded : NodeIdentity)
    (wrong : stored.ordinal ≠ decoded.ordinal) : rowAgrees stored decoded = false := by
  unfold rowAgrees
  apply decide_eq_false
  intro same
  exact wrong (congrArg NodeIdentity.ordinal same)

/-- The two comparisons at the end of verify. Digests are abstract outputs
    of the injected key service over canonical inputs. No collision claim is
    needed for the agreement theorem. -/
def approves (base current recomputedBase recomputedCurrent : String) : Bool :=
  decide (base = recomputedBase ∧ current = recomputedCurrent)

theorem a_successful_verification_agrees_on_both_digests
    (base current recomputedBase recomputedCurrent : String)
    (ok : approves base current recomputedBase recomputedCurrent = true) :
    base = recomputedBase ∧ current = recomputedCurrent := of_decide_eq_true ok

theorem changing_only_the_running_digest_refuses_approval (base current substituted : String)
    (different : substituted ≠ current) : approves base substituted base current = false := by
  simp [approves, different]

end Smithers.PersistedPlan
