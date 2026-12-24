import Std
import Init.Omega

namespace Smithers.EngineMigrations

inductive Route where
  | installed | unproven | skipped | forwardAppend | fresh
  deriving DecidableEq

/-- The five fixed package blocks are indexed by their offsets in pending.
    The greatest id in a block is drawn from the same ledger as the global
    high-water mark, so an installed block's head cannot exceed that mark. -/
def route (id highWater : Nat) (recorded ownsBlock : Bool) (head : Option Nat) : Route :=
  if recorded then .installed
  else if head.isSome && !ownsBlock then .unproven
  else if id > highWater then .fresh
  else if (head.map (fun last => decide (last < id))).getD false then .forwardAppend
  else .skipped

theorem recorded_migrations_never_rerun (id high : Nat) (owned : Bool) (head : Option Nat) :
    route id high true owned head = .installed := rfl

theorem an_installed_block_requires_a_known_record (id high head : Nat) :
    route id high false false (some head) = .unproven := rfl

theorem a_hole_in_an_installed_block_is_refused (id head high : Nat)
    (hole : id ≤ head) (within : head ≤ high) :
    route id high false true (some head) = .skipped := by
  have below : ¬ high < id := by omega
  simp [route, below, Nat.not_lt_of_ge hole]

theorem a_new_lower_block_is_refused (id high : Nat) (lower : id ≤ high) :
    route id high false true none = .skipped := by
  simp [route, Nat.not_lt_of_ge lower]

theorem an_installed_block_can_grow_below_the_global_cursor (id head high : Nat)
    (forward : head < id) (below : id ≤ high) :
    route id high false true (some head) = .forwardAppend := by
  simp [route, forward, Nat.not_lt_of_ge below]

theorem a_fresh_block_can_start_above_the_global_cursor (id high : Nat) (forward : high < id) :
    route id high false false none = .fresh := by
  simp [route, forward]

theorem an_owned_block_can_grow_above_the_global_cursor (id head high : Nat) (forward : high < id) :
    route id high false true (some head) = .fresh := by
  simp [route, forward]

/-- pending admits the declared name or an exact alias. write_ledger is
    reached only for an absent ID, preserving the spelling recorded earlier. -/
def acceptedName (recorded declared : String) (aliases : List String) : Prop :=
  recorded = declared ∨ recorded ∈ aliases

theorem declared_name_is_accepted (name : String) (aliases : List String) :
    acceptedName name name aliases := Or.inl rfl

theorem prior_alias_is_accepted (name declared : String) (aliases : List String)
    (known : name ∈ aliases) : acceptedName name declared aliases := Or.inr known

theorem an_unrelated_name_cannot_establish_ownership (name declared : String) (aliases : List String)
    (different : name ≠ declared) (unknown : name ∉ aliases) :
    ¬ acceptedName name declared aliases := by
  simp [acceptedName, different, unknown]

/-- Applying prior-block appends before the new forward pass preserves the
    loader's order, with stable ascending IDs inside each phase. -/
def work (plan : List Nat) (classify : Nat → Route) : List Nat :=
  plan.filter (fun id => classify id == .forwardAppend) ++ plan.filter (fun id => classify id == .fresh)

theorem pending_work_contains_only_the_two_admitted_routes
    (plan : List Nat) (classify : Nat → Route) (id : Nat) (member : id ∈ work plan classify) :
    id ∈ plan ∧ (classify id = .forwardAppend ∨ classify id = .fresh) := by
  have parts := List.mem_append.mp member
  rcases parts with earlier | later
  · have facts := List.mem_filter.mp earlier
    exact ⟨facts.1, Or.inl (by simpa using facts.2)⟩
  · have facts := List.mem_filter.mp later
    exact ⟨facts.1, Or.inr (by simpa using facts.2)⟩

theorem refused_migration_never_reaches_sql (plan : List Nat) (classify : Nat → Route)
    (id : Nat) (skipped : classify id = .skipped) : id ∉ work plan classify := by
  intro h
  have routes := (pending_work_contains_only_the_two_admitted_routes plan classify id h).2
  simp [skipped] at routes

/-- A single write transaction in run covers schema, backfill, and receipt
    publication. On a failure SQLite rolls back all three. -/
structure Image where
  objects : List String
  facts : List Nat
  receipts : List Nat
  deriving DecidableEq

def durable (original staged : Image) (commitSucceeded : Bool) : Image :=
  if commitSucceeded then staged else original

theorem failed_schema_write_cannot_publish_receipts (before staged : Image) :
    (durable before staged false).receipts = before.receipts := rfl

theorem failed_receipt_write_restores_schema_and_facts (before staged : Image) :
    (durable before staged false).objects = before.objects ∧
    (durable before staged false).facts = before.facts := ⟨rfl, rfl⟩

theorem successful_commit_publishes_all_changes (before staged : Image) :
    durable before staged true = staged := rfl

/-- append_legacy_fact skips an already observed identity. A new identity
    consumes one sequence reservation even when SQLite suppresses its insert
    because that identity is already in the compacted receipt table. -/
def reserve (next : Nat) (present : Bool) : Nat :=
  if present then next else next + 1

theorem an_existing_fact_consumes_no_sequence (next : Nat) :
    reserve next true = next := rfl

theorem a_new_fact_always_reserves_a_strict_successor (next : Nat) :
    next < reserve next false := Nat.lt_succ_self next

theorem suppressed_insert_cannot_recycle_its_sequence (next later : Nat)
    (future : reserve next false ≤ later) : next ≠ later := by
  have bound := a_new_fact_always_reserves_a_strict_successor next
  omega

end Smithers.EngineMigrations
