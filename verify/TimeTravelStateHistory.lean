import Std
import Init.Omega

namespace Smithers.TimeTravelStateHistory

structure Decision (Value : Type) where
  seq : Nat
  lineage : Option String
  state : Option Value

/-- The SQL range and lineage gates in prefix_state. The SQL ORDER BY gives
    the list in ascending sequence with at most one row per run and sequence. -/
def visible (frame : Nat) (lineage : String) (inherited : Bool) (row : Decision Value) : Bool :=
  row.seq ≤ frame && (inherited || row.lineage.isNone || row.lineage == some lineage)

def apply (frame : Nat) (lineage : String) (inherited : Bool)
    (current : Option Value) (row : Decision Value) : Option Value :=
  if visible frame lineage inherited row then row.state.or current else current

def prefixState (frame : Nat) (lineage : String) (inherited : Bool)
    (rows : List (Decision Value)) : Option Value :=
  rows.foldl (apply frame lineage inherited) none

theorem future_evidence_cannot_change_the_state (frame : Nat) (lineage : String) (inherited : Bool)
    (current : Option Value) (row : Decision Value) (future : frame < row.seq) :
    apply frame lineage inherited current row = current := by
  simp [apply, visible, Nat.not_le.mpr future]

theorem missing_state_keeps_the_previous_state (frame : Nat) (lineage : String) (inherited : Bool)
    (current : Option Value) (seq : Nat) (owner : Option String) :
    apply frame lineage inherited current ⟨seq, owner, none⟩ = current := by
  simp [apply]

theorem explicit_null_is_a_state_at_the_inclusive_boundary (seq : Nat) (lineage : String)
    (current : Option (Option Value)) :
    apply seq lineage false current ⟨seq, some lineage, some none⟩ = some none := by
  simp [apply, visible, Option.or]

theorem owned_state_uses_only_the_requested_lineage (seq : Nat) (owner lineage : String)
    (different : owner ≠ lineage) (current : Option Value) (next : Value) :
    apply seq lineage false current ⟨seq, some owner, some next⟩ = current := by
  simp [apply, visible, different]

theorem inherited_state_can_have_the_ancestors_lineage (seq : Nat) (owner lineage : String)
    (current : Option Value) (next : Value) :
    apply seq lineage true current ⟨seq, some owner, some next⟩ = some next := by
  simp [apply, visible, Option.or]

theorem untagged_state_remains_evidence (seq : Nat) (lineage : String) (next : Value) :
    apply seq lineage false none ⟨seq, none, some next⟩ = some next := by
  simp [apply, visible, Option.or]

theorem last_visible_state_replaces_the_prefix (rows : List (Decision Value))
    (seq frame : Nat) (lineage : String) (inherited : Bool) (next : Value)
    (within : seq ≤ frame) :
    prefixState frame lineage inherited (rows ++ [⟨seq, none, some next⟩]) = some next := by
  simp [prefixState, List.foldl_append, apply, visible, within, Option.or]

theorem append_future_state_keeps_the_prefix (rows : List (Decision Value))
    (seq frame : Nat) (lineage : String) (inherited : Bool) (next : Value)
    (future : frame < seq) :
    prefixState frame lineage inherited (rows ++ [⟨seq, none, some next⟩]) =
      prefixState frame lineage inherited rows := by
  simp [prefixState, List.foldl_append, future_evidence_cannot_change_the_state, future]

structure RunState (Value : Type) where
  payload : Value
  origins : Option (List String)
  parent : Option String
  other : List (String × Value)

/-- The field merge in restore_fork_origins after the generated v1 codec
    projects each typed struct. The schema excludes the overlaid fields
    from other and all three explicit assignments keep their v1 types. -/
def restore (historical current : RunState Value) : RunState Value :=
  match current.origins with
  | none => historical
  | some ids => { historical with
      payload := current.payload,
      origins := some ids,
      parent := current.parent.or historical.parent }

theorem legacy_fork_keeps_the_historical_state (historical current : RunState Value)
    (legacy : current.origins = none) : restore historical current = historical := by
  simp [restore, legacy]

theorem copied_history_keeps_the_forks_payload_and_key_origins (historical current : RunState Value)
    (ids : List String) (recorded : current.origins = some ids) :
    (restore historical current).payload = current.payload ∧ (restore historical current).origins = some ids := by
  simp [restore, recorded]

theorem a_recorded_parent_supersedes_the_historical_parent (historical current : RunState Value)
    (ids : List String) (parent : String) (recorded : current.origins = some ids)
    (owned : current.parent = some parent) :
    (restore historical current).parent = some parent := by
  simp [restore, recorded, owned, Option.or]

theorem an_absent_parent_preserves_the_historical_parent (historical current : RunState Value)
    (ids : List String) (recorded : current.origins = some ids)
    (absent : current.parent = none) :
    (restore historical current).parent = historical.parent := by
  simp [restore, recorded, absent, Option.or]

theorem historical_non_origin_fields_are_preserved (historical current : RunState Value) :
    (restore historical current).other = historical.other := by
  cases h : current.origins <;> simp [restore, h]

end Smithers.TimeTravelStateHistory
