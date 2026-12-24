import Std

namespace Smithers.CacheWrite

structure Entry where
  result : Nat
  metadata : Nat
  recordedAt : Nat
  deriving DecidableEq

inductive Outcome where
  | inserted | existingSame | conflict

structure CacheState where
  ledger : Option Entry
  head : Option Entry

/-- The immutable check and two writes in `write_cache`, under one SQLite transaction. -/
def write (state : CacheState) (item : Entry) (record : Bool) : CacheState × Outcome :=
  if record && state.ledger.isSome && decide (state.ledger ≠ some item) then (state, .conflict)
  else
    let ledger := if record then some item else state.ledger
    match state.head with
    | none => (⟨ledger, some item⟩, .inserted)
    | some current => (⟨ledger, some current⟩,
        if current.result = item.result then .existingSame else .conflict)

theorem mismatched_provenance_cannot_replace_head (prior item : Entry) (head : Option Entry)
    (different : prior ≠ item) :
    write ⟨some prior, head⟩ item true = (⟨some prior, head⟩, .conflict) := by
  simp [write, different]

theorem head_conflict_preserves_new_provenance (prior item : Entry) (different : prior.result ≠ item.result) :
    write ⟨none, some prior⟩ item true = (⟨some item, some prior⟩, .conflict) := by
  simp [write, different]

theorem same_head_result_preserves_head_metadata (prior item : Entry) (same : prior.result = item.result) :
    write ⟨none, some prior⟩ item true = (⟨some item, some prior⟩, .existingSame) := by
  simp [write, same]

theorem head_only_import_never_writes_ledger (state : CacheState) (item : Entry) :
    (write state item false).1.ledger = state.ledger := by
  simp [write]
  split <;> rfl

/-- Models the single-transaction replacement in `replace_heads`. The candidate lookup yields
matching immutable rows or `none`, as the exact `INSERT ... SELECT` does. -/
def rebuild (old : List Entry) (candidates : List (Option Entry)) (committed : Bool) : List Entry :=
  if committed then candidates.filterMap id else old

theorem failed_rebuild_preserves_heads (old : List Entry) (candidates : List (Option Entry)) :
    rebuild old candidates false = old := rfl

theorem missing_record_is_skipped (old : List Entry) (item : Entry) :
    rebuild old [none, some item] true = [item] := rfl

end Smithers.CacheWrite
