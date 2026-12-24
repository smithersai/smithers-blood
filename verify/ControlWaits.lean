import Std

namespace Smithers.ControlWaits

inductive Origin where
  | none
  | child
  | continuation
  | fork
  deriving DecidableEq

def origin (parent forked : Bool) (round : Nat) : Origin :=
  if forked then .fork
  else if round > 0 then .continuation
  else if parent then .child
  else .none

theorem fork_precedes_round_or_parent (parent : Bool) (round : Nat) :
    origin parent true round = .fork := rfl

theorem a_later_round_has_continuation_origin (parent : Bool) (round : Nat) :
    origin parent false (round + 1) = .continuation := by
  simp [origin]

/-- The recursive query traverses continuation edges and attached spawn edges. -/
def reachableEdge (continuation spawn detached : Bool) : Bool :=
  continuation || (spawn && !detached)

theorem a_detached_spawn_is_not_reachable (spawn : Bool) :
    reachableEdge false spawn true = false := by
  simp [reachableEdge]

theorem a_detach_flag_does_not_remove_the_continuation_edge (spawn detached : Bool) :
    reachableEdge true spawn detached = true := rfl

/-- A bounded walk represents candidate paths without going beyond the SQL depth. -/
def nextDepth (depth : Nat) : Option Nat :=
  if depth < 64 then some (depth + 1) else none

theorem no_expansion_past_the_depth_bound (depth : Nat) (bound : 64 ≤ depth) :
    nextDepth depth = none := by
  simp [nextDepth, Nat.not_lt.mpr bound]

theorem observed_paths_advance_exactly_once (depth child : Nat) (edge : nextDepth depth = some child) :
    child = depth + 1 := by
  unfold nextDepth at edge
  split at edge <;> simp_all

/-- The summary promotes an approval wait only if the parent is nonterminal. -/
def reportsApproval (terminal approvalWait : Bool) : Bool :=
  !terminal && approvalWait

theorem terminal_parent_cannot_be_reopened (approvalWait : Bool) :
    reportsApproval true approvalWait = false := rfl

theorem detached_or_absent_wait_cannot_change_status (terminal : Bool) :
    reportsApproval terminal false = false := by
  simp [reportsApproval]

end Smithers.ControlWaits
