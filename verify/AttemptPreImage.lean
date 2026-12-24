import Std

namespace Smithers.AttemptPreImage

structure Pointer where
  workspace : Nat
  commit : Nat
  operation : Nat
  deriving DecidableEq

structure Record where
  row : Option Pointer := none
  journal : Option Pointer := none
  deriving DecidableEq

/-- `pre_image_row` rechecks the admitted owner, running state, and
    cancellation inside the transaction that publishes the pointer. The
    injected Jujutsu snapshot is taken before opening that transaction. -/
def authorize (owner current : Nat) (running cancelled : Bool) : Bool :=
  decide (owner = current) && running && !cancelled

def coherent (record : Record) : Prop := record.row = record.journal

/-- `write_pre_image` preserves a prior durable winner. Otherwise its
    attempt metadata patch and journal append share one SQLite commit. The
    model assumes SQLite serializes writers and rolls back both on failure. -/
def publish (record : Record) (pointer : Pointer) (fenced committed : Bool) : Record :=
  if fenced && committed && record.row.isNone && record.journal.isNone
  then ⟨some pointer, some pointer⟩ else record

theorem stale_owner_cannot_publish (owner active : Nat) (different : owner ≠ active)
    (running cancelled committed : Bool) (record : Record) (pointer : Pointer) :
    publish record pointer (authorize owner active running cancelled) committed = record := by
  simp [authorize, publish, different]

theorem cancellation_blocks_the_current_owner (owner : Nat) (record : Record) (pointer : Pointer) :
    publish record pointer (authorize owner owner true true) true = record := by
  simp [authorize, publish]

theorem finished_attempt_does_not_get_a_new_pointer (owner : Nat) (record : Record) (pointer : Pointer) :
    publish record pointer (authorize owner owner false false) true = record := by
  simp [authorize, publish]

theorem failed_transaction_preserves_before_state (record : Record) (pointer : Pointer) (fenced : Bool) :
    publish record pointer fenced false = record := by simp [publish]

theorem publication_preserves_row_to_journal_coherence (record : Record) (pointer : Pointer)
    (fenced committed : Bool) (valid : coherent record) :
    coherent (publish record pointer fenced committed) := by
  unfold publish
  split
  · rfl
  · exact valid

theorem first_complete_capture_wins (previous next : Pointer) (fenced committed : Bool) :
    publish ⟨some previous, some previous⟩ next fenced committed = ⟨some previous, some previous⟩ := by
  simp [publish]

/-- `current_pre_image` compares the workspace identity and checks the
    snapshot journal receipt before returning the stored pointer. -/
def reuse (record : Record) (workspace : Nat) : Option Pointer :=
  match record.row, record.journal with
  | some row, some journal =>
      if row = journal ∧ row.workspace = workspace then some row else none
  | _, _ => none

theorem replay_fails_when_either_side_is_missing (pointer : Pointer) (workspace : Nat) :
    reuse ⟨some pointer, none⟩ workspace = none ∧ reuse ⟨none, some pointer⟩ workspace = none :=
  ⟨rfl, rfl⟩

theorem replay_cannot_redirect_a_recorded_workspace (pointer : Pointer) (workspace : Nat)
    (different : pointer.workspace ≠ workspace) : reuse ⟨some pointer, some pointer⟩ workspace = none := by
  simp [reuse, different]

theorem replay_returns_the_recorded_commit_and_operation (pointer : Pointer) :
    reuse ⟨some pointer, some pointer⟩ pointer.workspace = some pointer := by simp [reuse]

end Smithers.AttemptPreImage
