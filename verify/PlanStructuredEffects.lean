import Std
import Init.Omega

namespace Smithers.PlanStructuredEffects

/-- The static plan overlap predicate uses the include side of a glob.
    Execution may additionally refuse an excluded name. The static
    predicate is consequently conservative for every accepted include. -/
def admitted (included excluded : Bool) : Bool := included && !excluded
def staticOverlap (included : Bool) : Bool := included

theorem static_overlap_keeps_every_admitted_path (included excluded : Bool)
    (ok : admitted included excluded = true) : staticOverlap included = true := by
  cases included <;> cases excluded <;> simp_all [admitted, staticOverlap]

theorem an_exclusion_does_not_remove_the_static_candidate :
    staticOverlap true = true ∧ admitted true true = false := ⟨rfl, rfl⟩

/-- below compares the exact root or a continuation with its '/' separator. -/
def beneath (root path : List Nat) : Prop := ∃ remaining, path = root ++ remaining

theorem a_tree_covers_its_root (root : List Nat) : beneath root root := ⟨[], by simp⟩

theorem a_tree_covers_a_child_path (root : List Nat) (leaf : Nat) :
    beneath root (root ++ [leaf]) := ⟨[leaf], rfl⟩

theorem distinct_first_segments_do_not_alias (root path : Nat) (xs ys : List Nat)
    (distinct : root ≠ path) : ¬ beneath (root :: xs) (path :: ys) := by
  rintro ⟨suffix, same⟩
  exact distinct (List.cons.inj same).1.symm

/-- The match_pattern recurrence uses a less demanding suffix for both
    skip and consume. A trailing recursive wildcard applies only inside
    the loop over nonempty remaining path segments. -/
def recursionMeasure (segments remaining : Nat) : Nat := segments + remaining

theorem skipping_a_recursive_segment_decreases_work (segments remaining : Nat) (nonempty : segments > 0) :
    recursionMeasure (segments - 1) remaining < recursionMeasure segments remaining := by
  simp [recursionMeasure]
  omega

theorem consuming_a_path_segment_decreases_work (segments remaining : Nat) (nonempty : remaining > 0) :
    recursionMeasure segments (remaining - 1) < recursionMeasure segments remaining := by
  simp [recursionMeasure]
  omega

def recursiveTail (nonempty : Bool) : Bool := nonempty

theorem trailing_glob_cannot_consume_an_absent_separator : recursiveTail false = false := rfl

end Smithers.PlanStructuredEffects
