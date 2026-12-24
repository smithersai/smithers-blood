import Std

namespace Smithers.JujutsuRepository

/-- `revision_selector` chooses a constructor after the input's entire
    alphabet is classified. The CLI's `exactly(..., 1)` checks resolution
    cardinality against the pinned operation. -/
inductive Shape
  | workingCopy | workingParent | commit | change | invalid
  deriving DecidableEq

inductive Selector
  | workingCopy | workingParent | oneCommit | oneChange
  deriving DecidableEq

def selector : Shape → Option Selector
  | .workingCopy => some .workingCopy
  | .workingParent => some .workingParent
  | .commit => some .oneCommit
  | .change => some .oneChange
  | .invalid => none

theorem invalid_revision_never_produces_a_selector : selector .invalid = none := rfl

theorem change_selector_cannot_use_commit_namespace : selector .change ≠ some .oneCommit := by decide

theorem commit_selector_cannot_use_change_namespace : selector .commit ≠ some .oneChange := by decide

structure Pointer where
  commit : Nat
  change : Nat
  deriving DecidableEq

/-- `Jj.Native.snapshot` reads a concrete operation ID, then uses that ID
    for its commit and change query. The supplied reader represents a
    Jujutsu operation view that remains addressable after a later write. -/
def capture (operation : Nat) (lookup : Nat → Pointer) : Nat × Pointer :=
  (operation, lookup operation)

theorem both_snapshot_ids_come_from_the_reported_operation (op : Nat) (lookup : Nat → Pointer) :
    (capture op lookup).2 = lookup (capture op lookup).1 := rfl

theorem unrelated_operation_does_not_change_captured_ids (op : Nat) (before after : Nat → Pointer)
    (sameOperation : before op = after op) : capture op before = capture op after := by
  simp [capture, sameOperation]

/-- A populated lock directory has exclusive ownership under POSIX rename.
    `acquire_repository_lock` publishes a directory populated with one
    owner entry. Model that publication as an operation on one lock. -/
def acquire (candidate : Nat) : Option Nat → Option Nat
  | none => some candidate
  | some owner => some owner

def release (requester : Nat) : Option Nat → Option Nat
  | none => none
  | some owner => if requester = owner then none else some owner

theorem acquiring_empty_lock_publishes_owner (owner : Nat) :
    acquire owner none = some owner := rfl

theorem occupied_lock_keeps_original_owner (waiter owner : Nat) :
    acquire waiter (some owner) = some owner := rfl

theorem only_the_current_owner_can_release (caller owner : Nat) (different : caller ≠ owner) :
    release caller (some owner) = some owner := by simp [release, different]

theorem release_allows_the_next_claimant (owner next : Nat) :
    acquire next (release owner (some owner)) = some next := by simp [acquire, release]

/-- `dead_lock_owner` scopes process observations to this machine. A
    different start time is evidence only when both incarnations are known. -/
def dead (sameHost missing : Bool) (recorded current : Option Nat) : Bool :=
  sameHost && (missing || match recorded, current with
    | some original, some observed => decide (original ≠ observed)
    | _, _ => false)

theorem foreign_lock_is_never_reaped (missing : Bool) (recorded current : Option Nat) :
    dead false missing recorded current = false := rfl

theorem local_exited_owner_is_reaped (recorded current : Option Nat) :
    dead true true recorded current = true := rfl

theorem live_owner_with_unknown_start_is_kept (recorded : Option Nat) :
    dead true false recorded none = false := by cases recorded <;> rfl

theorem live_same_process_incarnation_is_kept (start : Nat) :
    dead true false (some start) (some start) = false := by simp [dead]

theorem recycled_pid_is_reaped (original observed : Nat) (different : original ≠ observed) :
    dead true false (some original) (some observed) = true := by simp [dead, different]

end Smithers.JujutsuRepository
