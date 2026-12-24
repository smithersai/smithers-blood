import Std
import Init.Omega

namespace Smithers.TimeTravelCarriedFork

def eligible (frame birth : Nat) : Prop := birth ≤ frame

def prefixRecord (horizon seq : Nat) (inbound : Option Nat) : Prop :=
  seq ≤ horizon ∧ match inbound with
  | some cutoff => seq < cutoff
  | none => seq < 9007199254740991

/-- Frame coordinates and spawn evidence are independent of the child's
    wall clock. A post-frame child is left to the next parent execution. -/
theorem future_spawn_cannot_be_carried (frame birth : Nat) (future : frame < birth) :
    ¬ eligible frame birth := by
  simp [eligible, Nat.not_le.mpr future]

theorem spawn_on_the_frame_is_eligible (frame : Nat) : eligible frame frame :=
  Nat.le_refl frame

/-- Every journal row copied by copy_fork_prefix for a carried child is
    below the selected frame and strictly before the first inbound event. -/
theorem the_first_inbound_event_is_never_copied (horizon inbound : Nat) :
    ¬ prefixRecord horizon inbound (some inbound) := by
  simp [prefixRecord]

theorem no_journal_row_survives_inbound_genesis (horizon seq : Nat) :
    ¬ prefixRecord horizon seq (some 0) := by
  simp [prefixRecord]

theorem a_child_event_within_the_cut_survives (horizon seq inbound : Nat)
    (within : seq ≤ horizon) (prior : seq < inbound) : prefixRecord horizon seq (some inbound) :=
  ⟨within, prior⟩

theorem a_child_event_after_the_edited_attempt_cannot_be_replayed (edited seq : Nat)
    (later : edited < seq) (inbound : Option Nat) : ¬ prefixRecord edited seq inbound := by
  intro h
  have earlier := h.1
  omega

theorem no_input_cut_keeps_the_selected_prefix (horizon seq : Nat) (within : seq ≤ horizon)
    (safe : seq < 9007199254740991) : prefixRecord horizon seq none := ⟨within, safe⟩

structure Source where
  name : String
  origins : List String

structure Destination where
  name : String
  parent : String
  origins : List String

/-- The carried child links to the new parent and keeps the original
    step-key origin so durable receipts are addressed by the replay key. -/
def bind (source : Source) (newParent newChild : String) : Destination :=
  ⟨newChild, newParent, source.name :: source.origins⟩

theorem the_carried_child_is_owned_by_the_new_parent (source : Source) (parent child : String) :
    (bind source parent child).parent = parent := rfl

theorem the_original_attempt_origin_remains_first (source : Source) (parent child : String) :
    (bind source parent child).origins.head? = some source.name := rfl

/-- The mutation in create_fork touches root and carried rows through one
    transaction, whose writes are unpublished if any carried child fails. -/
def publish (root : String) (children : List String) (ready : Bool) : List String :=
  if ready then root :: children else []

theorem a_carried_child_failure_rolls_back_the_root (root : String) (children : List String) :
    root ∉ publish root children false := by
  simp [publish]

theorem both_parent_and_children_are_published_together (root : String) (children : List String) :
    publish root children true = root :: children := rfl

end Smithers.TimeTravelCarriedFork
