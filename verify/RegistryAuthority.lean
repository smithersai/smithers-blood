import Std

namespace Smithers.RegistryAuthority

/-- `narrow_delegation` filters declared capabilities by exact grant
    membership or a wildcard and then retains their first occurrences. This
    models membership before deduplication, which preserves membership. -/
def delegated (wildcard : Bool) (grant declared : List Nat) : List Nat :=
  declared.filter fun capability => wildcard || grant.contains capability

theorem delegation_never_adds_an_undeclared_capability (wildcard : Bool) (grant declared : List Nat) (capability : Nat)
    (result : capability ∈ delegated wildcard grant declared) : capability ∈ declared := by
  exact (List.mem_filter.mp result).1

theorem without_wildcard_a_result_requires_the_exact_grant (grant declared : List Nat) (capability : Nat)
    (result : capability ∈ delegated false grant declared) : capability ∈ grant := by
  simpa using (List.mem_filter.mp result).2

theorem wildcard_retains_each_declared_capability (grant declared : List Nat) (capability : Nat) :
    capability ∈ delegated true grant declared ↔ capability ∈ declared := by simp [delegated]

/-- `max_tier` uses the order sealed, compensable, irreversible. A caller's
    effect declaration can raise the inferred tier but cannot lower it. -/
def projectedTier (inferred declared : Nat) (conservative : Bool) : Nat :=
  if conservative then 2 else max inferred declared

theorem declared_tier_cannot_lower_inferred_tier (inferred declared : Nat) (conservative : Bool)
    (validInference : inferred ≤ 2) : inferred ≤ projectedTier inferred declared conservative := by
  cases conservative
  · exact Nat.le_max_left _ _
  · exact validInference

theorem unreadable_or_wildcard_authority_is_irreversible (inferred declared : Nat) :
    projectedTier inferred declared true = 2 := rfl

/-- `relative_write` first rejects schemes, absolute paths, expansion
    markers, and an initial home segment. Its remaining lexical check
    scans path segments at nonnegative depth. -/
inductive Component
  | present | current | parent
  deriving DecidableEq

def depthAfter : Nat → List Component → Option Nat
  | depth, [] => some depth
  | depth, .current :: tail => depthAfter depth tail
  | depth, .present :: tail => depthAfter (depth + 1) tail
  | 0, .parent :: _ => none
  | depth + 1, .parent :: tail => depthAfter depth tail

theorem parent_at_root_is_refused (more : List Component) :
    depthAfter 0 (.parent :: more) = none := rfl

theorem a_real_segment_balances_one_parent (depth : Nat) (more : List Component) :
    depthAfter depth (.present :: .parent :: more) = depthAfter depth more := rfl

theorem entering_one_segment_does_not_permit_two_parents_at_root (more : List Component) :
    depthAfter 0 (.present :: .parent :: .parent :: more) = none := rfl

def writable (hasConfiningSyntax : Bool) (path : List Component) : Bool :=
  hasConfiningSyntax && (depthAfter 0 path).isSome

theorem lexical_confinement_requires_both_syntax_and_balanced_parents (hasConfiningSyntax : Bool)
    (path : List Component) (allowed : writable hasConfiningSyntax path = true) :
    hasConfiningSyntax = true ∧ (depthAfter 0 path).isSome = true :=
  Bool.and_eq_true_iff.mp allowed

end Smithers.RegistryAuthority
