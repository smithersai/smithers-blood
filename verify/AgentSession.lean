import Std

namespace Smithers.AgentSession

inductive Phase where
  | ready | parked | completed | exhausted
  deriving DecidableEq

inductive Decision where
  | continue | park | complete
  deriving DecidableEq

structure State where
  limit : Nat
  next : Nat
  phase : Phase
  pending : Option Nat
  receipts : List (Nat × Phase)
  deriving DecidableEq

/-- A pin models the equality class of both the source and catalog digests.
    The caller supplies the durable identity of the frame, not the host. -/
def reserve (s : State) (frame budget pin : Nat) : State :=
  if budget = s.limit ∧ frame = s.next ∧ s.phase = .ready ∧ frame < s.limit ∧ s.pending = none
  then { s with pending := some pin }
  else s

def successor (decision : Decision) (frame limit : Nat) : Phase :=
  match decision with
  | .park => .parked
  | .complete => .completed
  | .continue => if frame + 1 = limit then .exhausted else .ready

/-- `publish_session_frame` checks the pinned identity and finished tool link.
    Both `write_session_frame` and `advance_session` take effect only at commit. -/
def publish (s : State) (frame pin : Nat) (decision : Decision) (finished committed : Bool) : State :=
  if finished = true ∧ committed = true ∧ frame = s.next ∧ s.phase = .ready ∧
    s.pending = some pin ∧ frame < s.limit
  then
    let phase := successor decision frame s.limit
    { s with next := frame + 1, phase, pending := none, receipts := s.receipts ++ [(frame, phase)] }
  else s

theorem pin_does_not_change_cursor_or_publish (s : State) (frame budget pin : Nat) :
    (reserve s frame budget pin).next = s.next ∧ (reserve s frame budget pin).receipts = s.receipts := by
  unfold reserve
  split <;> simp

theorem pin_checks_exact_budget (s : State) (frame budget pin : Nat) (h : budget ≠ s.limit) :
    reserve s frame budget pin = s := by simp [reserve, h]

theorem retry_cannot_replace_a_pinned_request (s : State) (frame budget pin prior : Nat)
    (h : s.pending = some prior) : reserve s frame budget pin = s := by simp [reserve, h]

theorem successful_reserve_pins_the_request (s : State) (pin : Nat)
    (ready : s.phase = .ready) (room : s.next < s.limit) (openPin : s.pending = none) :
    (reserve s s.next s.limit pin).pending = some pin := by simp [reserve, ready, room, openPin]

theorem missing_tool_completion_cannot_publish (s : State) (frame pin : Nat) (decision : Decision)
    (committed : Bool) : publish s frame pin decision false committed = s := by simp [publish]

theorem rollback_keeps_both_cursor_and_receipts (s : State) (frame pin : Nat) (decision : Decision)
    (finished : Bool) : publish s frame pin decision finished false = s := by simp [publish]

theorem ahead_or_behind_cannot_publish (s : State) (frame pin : Nat) (decision : Decision)
    (h : frame ≠ s.next) : publish s frame pin decision true true = s := by simp [publish, h]

theorem wrong_pin_cannot_publish (s : State) (frame pin : Nat) (decision : Decision)
    (h : s.pending ≠ some pin) : publish s frame pin decision true true = s := by simp [publish, h]

theorem closed_session_cannot_publish (s : State) (frame pin : Nat) (decision : Decision)
    (h : s.phase ≠ .ready) : publish s frame pin decision true true = s := by simp [publish, h]

theorem budget_refusal_does_not_publish (s : State) (frame pin : Nat) (decision : Decision)
    (h : s.limit ≤ frame) : publish s frame pin decision true true = s := by
  simp [publish, Nat.not_lt_of_ge h]

theorem commits_exactly_one_receipt (s : State) (pin : Nat) (decision : Decision)
    (ready : s.phase = .ready) (room : s.next < s.limit) (h : s.pending = some pin) :
    let next := publish s s.next pin decision true true
    next.next = s.next + 1 ∧ next.receipts = s.receipts ++ [(s.next, successor decision s.next s.limit)] ∧
      next.pending = none := by simp [publish, ready, room, h]

theorem historical_receipts_are_a_prefix (s : State) (frame pin : Nat) (decision : Decision)
    (finished committed : Bool) : ∃ tail, (publish s frame pin decision finished committed).receipts = s.receipts ++ tail := by
  unfold publish
  split
  · exact ⟨_, rfl⟩
  · exact ⟨[], by simp⟩

theorem competing_publications_cannot_advance_twice (s : State) (frame pin rival : Nat)
    (a b : Decision) (finished committed : Bool) :
    let first := publish s frame pin a finished committed
    finished = true → committed = true → frame = s.next → s.phase = .ready →
    s.pending = some pin → frame < s.limit → publish first frame rival b true true = first := by
  intro first hf hc he hr hp hb
  have prior : first.next = frame + 1 := by
    subst finished
    subst committed
    subst frame
    exact (commits_exactly_one_receipt s pin a hr hb hp).1
  exact ahead_or_behind_cannot_publish first frame rival b (by omega)

theorem published_cursor_respects_budget (s : State) (frame pin : Nat) (decision : Decision)
    (h : s.next ≤ s.limit) (finished committed : Bool) :
    (publish s frame pin decision finished committed).next ≤ s.limit := by
  unfold publish
  split
  · rename_i accepted
    exact accepted.2.2.2.2.2
  · exact h

theorem last_continue_is_exhausted (frame : Nat) : successor .continue frame (frame + 1) = .exhausted := by
  simp [successor]

theorem a_park_has_its_own_phase_even_at_budget (frame limit : Nat) : successor .park frame limit = .parked := rfl

theorem completion_has_its_own_phase_even_at_budget (frame limit : Nat) : successor .complete frame limit = .completed := rfl

end Smithers.AgentSession
