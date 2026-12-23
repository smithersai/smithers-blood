import Std

namespace Smithers.Discovery

/-- The directory walker visits the root at zero and descends only below 32. -/
inductive Reachable : Nat → Prop
  | root : Reachable 0
  | child : Reachable depth → depth < 32 → Reachable (depth + 1)

theorem depth_ceiling {depth : Nat} (h : Reachable depth) : depth ≤ 32 := by
  cases h with
  | root => decide
  | child _ step => omega

/-- The prefix scanner advances by a byte, or the width of a recognized terminator. -/
def Width (offset total width : Nat) : Prop :=
  offset < total ∧ (width = 1 ∨ (width = 3 ∧ 3 ≤ total - offset))

theorem scan_step_inside (h : Width offset total width) :
    offset < offset + width ∧ offset + width ≤ total := by
  obtain ⟨less, one | ⟨three, available⟩⟩ := h
  · omega
  · omega

/-- The fence is tested only at a known newline or at the end of a complete file. -/
def AcceptsClosing (offset total : Nat) (complete newline : Bool) : Prop :=
  (offset = total ∧ complete = true) ∨ (offset < total ∧ newline = true)

theorem prefix_does_not_create_fence (h : AcceptsClosing total total false newline) : False := by
  rcases h with ⟨_, complete⟩ | ⟨less, _⟩
  · contradiction
  · exact (Nat.lt_irrefl total) less

#print axioms depth_ceiling
#print axioms scan_step_inside
#print axioms prefix_does_not_create_fence

end Smithers.Discovery
