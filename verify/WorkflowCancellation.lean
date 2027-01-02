import Std

namespace Smithers.WorkflowCancellation

inductive Admission where
  | allowed | cancelled | fenced
  deriving DecidableEq

/-- `settle_attempt` gates settlement under the SQLite write lock after both fences. -/
def admit (owner attemptOwner guarded : Bool) (requestAt : Option Nat) : Admission :=
  if !(owner && attemptOwner) then .fenced
  else if guarded && requestAt.isSome then .cancelled
  else .allowed

theorem lost_owner_always_fences (attempt guarded : Bool) (request : Option Nat) :
    admit false attempt guarded request = .fenced := rfl

theorem observed_request_wins_guarded_settlement (atMs : Nat) :
    admit true true true (some atMs) = .cancelled := rfl

theorem observation_includes_time_zero : admit true true true (some 0) = .cancelled := rfl

theorem unguarded_settlement_preserves_previous_admission (request : Option Nat) :
    admit true true false request = .allowed := rfl

/-- Models `coalesce` in `write_acknowledgement`, including repeat pulses. -/
def remember (previous : Option Nat) (current : Nat) : Option Nat :=
  some (previous.getD current)

theorem remembers_first_receipt (first later : Nat) : remember (some first) later = some first := rfl

theorem repeats_do_not_replace_receipt (first later : Nat) :
    remember (remember none first) later = some first := rfl

/-- The cancellation terminal transition writes its acknowledgement and status together. -/
def finish (ack : Option Nat) (now : Nat) (owned requested committed : Bool) : Bool × Option Nat :=
  if owned && requested && committed then (true, remember ack now) else (false, ack)

theorem terminal_refusal_keeps_ack (ack : Option Nat) (time : Nat) (owned requested : Bool) :
    finish ack time owned requested false = (false, ack) := by simp [finish]

theorem terminal_cancel_contains_ack (ack : Option Nat) (time : Nat) :
    (finish ack time true true true).2.isSome = true := rfl

/-- The registered root path starts with a locally checked name, raw definition,
    canonical payload and well-formed key. A cancellation can use the stored key
    directly. A normal drive has to match both preflight and the saved key.
    This models equality checks, not how the key was computed. -/
def boundKey (pin stored : String) (prepared : Option String) (cancelling : Bool) : Prop :=
  if cancelling then stored = pin
  else ∃ k, prepared = some k ∧ k = pin ∧ stored = k

theorem both_drive_paths_reject_a_replaced_key (pin stored : String)
    (prepared : Option String) (changed : stored ≠ pin) (cancelling : Bool) :
    ¬ boundKey pin stored prepared cancelling := by
  cases cancelling
  · rintro ⟨k, _, h, hs⟩
    exact changed (hs.trans h)
  · exact changed

theorem a_retired_handler_only_allows_cancellation (pin stored : String) (cancelling : Bool) :
    boundKey pin stored none cancelling ↔ cancelling = true ∧ stored = pin := by
  cases cancelling <;> simp [boundKey]

/-- Snapshot fields read before the liveness probe. The owner token includes
    host, PID and nonce. A recovery probe here has already passed same-host,
    distinct PID and valid identifier checks. Only a missing process is evidence.
    The store must still grant the claim before any finish. -/
structure Probe where
  owner : String
  heartbeat : Nat
  checkedAt : Nat
  missing : Bool

structure Row where
  runId : String
  parent : Option String
  state : String
  status : String
  owner : Option String
  heartbeat : Option Nat
  claim : Option String
  claimedAt : Option Nat
  requestedAt : Option Nat

/-- Eligibility for a recorded cancellation on resume_existing. No probe
    represents ordinary resume with neither a snapshot nor evidence. A probe
    represents a running snapshot with a recorded owner and heartbeat. -/
def eligible (row : Row) (probe : Option Probe) : Prop :=
  row.requestedAt ≠ none ∧ row.claim = none ∧ row.claimedAt = none ∧
  match probe with
  | none => row.owner = none ∧
      (row.status = "pending" ∨ row.status = "suspended" ∨ row.status = "cancelled")
  | some p => row.status = "running" ∧ row.owner = some p.owner ∧
      row.heartbeat = some p.heartbeat ∧ p.missing = true ∧
      ¬(p.heartbeat ≥ p.checkedAt ∨ p.checkedAt - p.heartbeat ≤ 30000)

theorem an_owned_cancellation_needs_exact_stale_evidence (row : Row)
    (owner : String) (probe : Option Probe) (owned : row.owner = some owner)
    (ok : eligible row probe) :
    ∃ p, probe = some p ∧ p.owner = owner ∧ row.heartbeat = some p.heartbeat ∧
      p.missing = true ∧ p.heartbeat + 30000 < p.checkedAt := by
  obtain ⟨_, _, _, h⟩ := ok
  cases probe with
  | none => simp [owned] at h
  | some p =>
    obtain ⟨_, same, pulse, missing, stale⟩ := h
    exact ⟨p, rfl, Option.some.inj (same.symm.trans owned), pulse, missing, by omega⟩

theorem a_renewal_invalidates_even_a_stale_probe (row : Row) (p : Probe) (later : Nat)
    (renewed : p.heartbeat < later) :
    ¬ eligible { row with heartbeat := some later } (some p) := by
  intro ok
  have same : some later = some p.heartbeat := ok.2.2.2.2.2.1
  exact (Nat.ne_of_lt renewed) (Option.some.inj same.symm)

/-- After a successful claim, verify_owned compares the complete saved bytes
    and fences an already observed request. A new request is permitted. This
    is the live finish path, not terminal replay, which takes no claim. -/
def afterClaim (before current : Row) (id claimant : String) : Prop :=
  current.owner = some claimant ∧ current.status = "running" ∧
  current.runId = id ∧ current.parent = before.parent ∧ current.state = before.state ∧
  (before.requestedAt ≠ none → current.requestedAt = before.requestedAt)

theorem an_eligible_claim_preserves_identity_and_first_request (before current : Row)
    (id claimant : String) (probe : Option Probe) (ok : eligible before probe)
    (root : before.parent = none) (checked : afterClaim before current id claimant) :
    current.runId = id ∧ current.parent = none ∧ current.owner = some claimant ∧
    current.state = before.state ∧
    ∃ atMs, before.requestedAt = some atMs ∧ current.requestedAt = some atMs := by
  obtain ⟨owner, _, run, parent, state, receipt⟩ := checked
  refine ⟨run, parent.trans root, owner, state, ?_⟩
  cases stamp : before.requestedAt with
  | none => exact (ok.1 stamp).elim
  | some t => exact ⟨t, rfl, (receipt ok.1).trans stamp⟩

end Smithers.WorkflowCancellation
