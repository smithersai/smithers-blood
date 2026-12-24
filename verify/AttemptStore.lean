import Std

namespace Smithers.AttemptStore

inductive Verdict where
  | missing
  | fenceLost
  | stateChanged
  | admitted
  deriving DecidableEq

/-- The checks in edit_attempt_in under the SQLite writer transaction. -/
def admitEdit (existing owned lifecycle inProgress : Bool) : Verdict :=
  if !existing then .missing
  else if !owned then .fenceLost
  else if lifecycle && !inProgress then .stateChanged
  else .admitted

theorem missing_attempt_precedes_fence (owned lifecycle active : Bool) :
    admitEdit false owned lifecycle active = .missing := rfl

theorem stale_owner_cannot_edit (lifecycle active : Bool) :
    admitEdit true false lifecycle active = .fenceLost := rfl

theorem terminal_attempt_refuses_lifecycle_edit :
    admitEdit true true true false = .stateChanged := rfl

theorem terminal_attempt_accepts_owned_payload_patch :
    admitEdit true true false false = .admitted := rfl

/-- The existing-state branch in put_attempt_in can replace only in upsert mode. -/
def mayReplace (upsert inProgress : Bool) : Bool := upsert && inProgress

theorem existing_attempt_is_first_writer_wins_in_insert_mode (active : Bool) :
    mayReplace false active = false := rfl

theorem terminal_attempt_cannot_be_replaced_by_put (upsert : Bool) :
    mayReplace upsert false = false := by
  simp [mayReplace]

inductive PutResult where
  | runNotFound
  | fenceLost
  | inserted
  | upserted
  | existingSame
  | conflict
  deriving DecidableEq

/-- The presence of an attempt carries its persisted in-progress membership. -/
def put (runExists owned upsert same : Bool) (existing : Option Bool) : PutResult :=
  if !runExists then .runNotFound
  else if !owned then .fenceLost
  else match existing with
    | none => .inserted
    | some inProgress => if mayReplace upsert inProgress then .upserted
                         else if same then .existingSame else .conflict

theorem missing_run_cannot_observe_retry_comparison (owned upsert same : Bool) (existing : Option Bool) :
    put false owned upsert same existing = .runNotFound := rfl

theorem stale_owner_cannot_observe_retry_comparison (upsert same : Bool) (existing : Option Bool) :
    put true false upsert same existing = .fenceLost := rfl

theorem retry_of_same_terminal_attempt_reuses_committed_row (upsert : Bool) :
    put true true upsert true (some false) = .existingSame := by
  simp [put, mayReplace]

theorem retry_of_different_terminal_attempt_reports_conflict (upsert : Bool) :
    put true true upsert false (some false) = .conflict := by
  simp [put, mayReplace]

/-- The same maximum as heartbeat_at_ms in write_attempt_edit. -/
def advance (previous : Option Nat) (now : Nat) : Nat := max (previous.getD now) now

theorem heartbeat_preserves_prior_time (previous now : Nat) :
    previous ≤ advance (some previous) now := by
  exact Nat.le_max_left previous now

theorem heartbeat_covers_reported_time (previous : Option Nat) (now : Nat) :
    now ≤ advance previous now := by
  exact Nat.le_max_right (previous.getD now) now

inductive Value where
  | null
  | body (id : Nat)

/-- SQL NULL means absence, while the encoded JSON null is a stored value. -/
def saveField (previous supplied : Option Value) : Option Value := supplied.or previous

theorem omitted_payload_preserves_recorded_value (previous : Option Value) :
    saveField previous none = previous := rfl

theorem explicit_json_null_replaces_prior_value (previous : Option Value) :
    saveField previous (some .null) = some .null := rfl

/-- The writer exposes a result only after COMMIT. -/
def publish (committed : Bool) (before proposed : α) : α :=
  if committed then proposed else before

theorem rejected_mutation_preserves_snapshot (before proposed : α) :
    publish false before proposed = before := rfl

/-- Natural keys abstract the strict SQLite order on (step_key_digest, attempt). -/
def replayPage (rows : List Nat) (cursor limit : Nat) : List Nat :=
  (rows.filter (fun key => decide (cursor < key))).take limit

theorem page_keys_are_strictly_after_cursor (rows : List Nat) (cursor limit key : Nat)
    (present : key ∈ replayPage rows cursor limit) : cursor < key := by
  have filtered : key ∈ rows.filter (fun candidate => decide (cursor < candidate)) :=
    List.mem_of_mem_take present
  exact of_decide_eq_true (List.mem_filter.mp filtered).2

theorem lookahead_checks_at_most_one_extra (rows : List Nat) (cursor limit : Nat) :
    (replayPage rows cursor (limit + 1)).length ≤ limit + 1 := by
  simp only [replayPage, List.length_take]
  exact Nat.min_le_left _ _

theorem next_page_cannot_repeat_a_key_at_or_before_cursor (rows : List Nat)
    (cursor limit key : Nat) (seen : key ≤ cursor) : key ∉ replayPage rows cursor limit := by
  intro present
  exact (Nat.not_lt_of_ge seen) (page_keys_are_strictly_after_cursor rows cursor limit key present)

theorem admitted_payload_debits_budget_exactly (bytes remaining : Nat) (fits : bytes ≤ remaining) :
    remaining - bytes + bytes = remaining := by
  exact Nat.sub_add_cancel fits

end Smithers.AttemptStore
