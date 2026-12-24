import Std

namespace Smithers.WorkflowChildWait

inductive Receipt where
  | absent | opened | terminal (output : Nat)
  deriving DecidableEq

inductive Child where
  | absent | openRun | terminal (output : Nat)
  deriving DecidableEq

inductive Route where
  | createAndPark | park | missing | settle (output : Nat) | replay (output : Nat)
  deriving DecidableEq

/-- The admitted, uncancelled branch of await_child. The caller has checked the
    parent owner, child binding, and both plan keys inside the SQLite write transaction. -/
def route : Receipt → Child → Route
  | .terminal value, _ => .replay value
  | .opened, .absent => .missing
  | .absent, .absent => .createAndPark
  | _, .openRun => .park
  | _, .terminal value => .settle value

theorem missing_opened_child_is_never_recreated : route .opened .absent = .missing := rfl

theorem retained_result_survives_child_removal (value : Nat) :
    route (.terminal value) .absent = .replay value := rfl

theorem open_child_keeps_parent_parked : route .opened .openRun = .park := rfl

theorem terminal_child_can_resolve_parent (value : Nat) :
    route .opened (.terminal value) = .settle value := rfl

/-- The transaction creating a child also creates the receipt and releases the
    parent's lease. The Boolean outcome abstracts SQLite's commit or rollback. -/
structure Launch where
  child : Child
  receipt : Receipt
  parentParked : Bool
  deriving DecidableEq

def launch (prior : Launch) (committed : Bool) : Launch :=
  if committed then ⟨.openRun, .opened, true⟩ else prior

theorem launch_rollback_preserves_all_three_records (prior : Launch) : launch prior false = prior := rfl

theorem committed_launch_creates_receipt_before_parent_can_be_reclaimed (prior : Launch) :
    launch prior true = ⟨.openRun, .opened, true⟩ := rfl

def cancelOpen (terminal : Bool) (recorded : Option Nat) (parentStamp : Nat) : Option Nat :=
  if terminal then recorded else recorded.or (some parentStamp)

theorem cancelling_parent_preserves_first_child_request (terminal : Bool) (first later : Nat) :
    cancelOpen terminal (some first) later = some first := by
  cases terminal <;> rfl

theorem cancelling_parent_does_not_cancel_terminal_child (stamp : Nat) :
    cancelOpen true none stamp = none := rfl

end Smithers.WorkflowChildWait
