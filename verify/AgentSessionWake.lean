import Std

namespace Smithers.AgentSessionWake

structure Request where
  frame : Nat
  event : Nat
  reason : Nat
  deriving DecidableEq

structure State where
  cursor : Nat
  limit : Nat
  parked : Option (Nat × Nat)
  wakes : List Request
  deriving DecidableEq

/-- `recorded_wake` reads both unique keys. Either prior match fences publication. -/
def conflicts (s : State) (request : Request) : Bool :=
  s.wakes.any fun prior => decide (prior.frame = request.frame ∨ prior.event = request.event)

/-- The optional park is the validated transition of `read_retained_park`.
    Publication assumes the associated tool link is finished and SQLite commits
    the receipt and reopened session together. -/
def wake (s : State) (request : Request) (finished committed : Bool) : State :=
  if conflicts s request = false ∧ s.parked = some (request.frame, request.reason) ∧
    s.cursor = request.frame + 1 ∧ s.cursor < s.limit ∧ finished = true ∧ committed = true
  then { s with parked := none, wakes := s.wakes ++ [request] }
  else s

def replay (s : State) (request : Request) : Bool :=
  s.wakes.any fun prior => decide (prior = request)

theorem exact_recorded_request_replays (s : State) (request : Request) (h : request ∈ s.wakes) :
    replay s request = true := by
  simp [replay]
  exact h

theorem replay_requires_exact_recorded_request (s : State) (request : Request) (h : replay s request = true) :
    request ∈ s.wakes := by simpa [replay] using h

theorem historical_frame_blocks_new_wake (s : State) (prior request : Request)
    (known : prior ∈ s.wakes) (same : prior.frame = request.frame) : conflicts s request = true := by
  simp [conflicts, List.any_eq_true]
  exact ⟨prior, known, Or.inl same⟩

theorem historical_event_cannot_be_used_again (s : State) (prior request : Request)
    (known : prior ∈ s.wakes) (same : prior.event = request.event) : conflicts s request = true := by
  simp [conflicts, List.any_eq_true]
  exact ⟨prior, known, Or.inr same⟩

theorem conflict_never_changes_state (s : State) (request : Request)
    (h : conflicts s request = true) (finished committed : Bool) : wake s request finished committed = s := by
  simp [wake, h]

theorem no_park_cannot_be_woken (s : State) (request : Request) (h : s.parked = none) :
    wake s request true true = s := by simp [wake, h]

theorem wrong_reason_cannot_wake (s : State) (request : Request) (reason : Nat)
    (h : s.parked = some (request.frame, reason)) (different : reason ≠ request.reason) :
    wake s request true true = s := by simp [wake, h, different]

theorem wrong_generation_cannot_wake (s : State) (request : Request) (h : s.cursor ≠ request.frame + 1) :
    wake s request true true = s := by simp [wake, h]

theorem exhausted_budget_cannot_wake (s : State) (request : Request) (h : s.limit ≤ s.cursor) :
    wake s request true true = s := by simp [wake, Nat.not_lt_of_ge h]

theorem unfinished_tool_link_cannot_wake (s : State) (request : Request) (committed : Bool) :
    wake s request false committed = s := by simp [wake]

theorem rollback_keeps_park_and_receipts (s : State) (request : Request) (finished : Bool) :
    wake s request finished false = s := by simp [wake]

theorem wake_does_not_consume_a_frame (s : State) (request : Request) (finished committed : Bool) :
    (wake s request finished committed).cursor = s.cursor ∧ (wake s request finished committed).limit = s.limit := by
  unfold wake
  split <;> simp

theorem accepted_wake_records_one_receipt_and_clears_wait (s : State) (request : Request)
    (unique : conflicts s request = false) (park : s.parked = some (request.frame, request.reason))
    (cursor : s.cursor = request.frame + 1) (room : s.cursor < s.limit) :
    (wake s request true true).wakes = s.wakes ++ [request] ∧ (wake s request true true).parked = none := by
  simp [wake, unique, park, cursor, cursor ▸ room]

theorem committed_wake_fences_competing_event (s : State) (request rival : Request)
    (unique : conflicts s request = false) (park : s.parked = some (request.frame, request.reason))
    (cursor : s.cursor = request.frame + 1) (room : s.cursor < s.limit) (same : request.frame = rival.frame) :
    wake (wake s request true true) rival true true = wake s request true true := by
  have evidence := (accepted_wake_records_one_receipt_and_clears_wait s request unique park cursor room).1
  have known : request ∈ (wake s request true true).wakes := by simp [evidence]
  exact conflict_never_changes_state _ rival (historical_frame_blocks_new_wake _ request rival known same) true true

end Smithers.AgentSessionWake
