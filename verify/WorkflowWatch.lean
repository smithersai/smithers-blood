import Std

namespace Smithers.WorkflowWatch

structure Tick where
  pause : Bool
  pages : Nat
  deriving DecidableEq

/-- The poller yields at end-of-page-stream or at its page budget. -/
def tick (pages : Nat) (more : Bool) : Tick :=
  if !more || decide (32 ≤ pages + 1) then ⟨true, 0⟩ else ⟨false, pages + 1⟩

theorem end_of_stream_yields (pages : Nat) : tick pages false = ⟨true, 0⟩ := rfl

theorem page_budget_yields (pages : Nat) (used : 32 ≤ pages + 1) :
    tick pages true = ⟨true, 0⟩ := by
  simp [tick, used]

theorem next_page_before_budget_advances_counter (pages : Nat) (room : pages + 1 < 32) :
    tick pages true = ⟨false, pages + 1⟩ := by
  simp [tick, Nat.not_le.mpr room]

/-- The delay in `watch_delay`, in milliseconds for a validated polling period. -/
def delay (poll failures : Nat) : Nat :=
  min 30000 (poll * 2 ^ min failures 10)

theorem backoff_never_exceeds_cap (poll failures : Nat) :
    delay poll failures ≤ 30000 := Nat.min_le_left _ _

theorem exponent_saturates (poll failures : Nat) (bound : 10 ≤ failures) :
    delay poll failures = delay poll 10 := by
  simp [delay, Nat.min_eq_right bound]

/-- Monotonic retry time with the clamped unsigned addition in `next_retry_ns`. -/
def eligible (ceiling now nanos : Nat) : Nat :=
  now + min nanos (ceiling - now)

theorem retry_never_precedes_current_time (ceiling now nanos : Nat) :
    now ≤ eligible ceiling now nanos := Nat.le_add_right _ _

theorem retry_time_cannot_overflow (ceiling now nanos : Nat) (valid : now ≤ ceiling) :
    eligible ceiling now nanos ≤ ceiling := by
  have bounded := Nat.min_le_right nanos (ceiling - now)
  unfold eligible
  omega

theorem timestamps_already_at_ceiling_stay_there (ceiling nanos : Nat) :
    eligible ceiling ceiling nanos = ceiling := by
  simp [eligible]

/-- Each result encodes a successful drive or a recoverable error as none.
    Cleanup failure carries its optional provider code. This models the ordered
    scan in ensure_released once the command has published its partial page. -/
def releaseFault : List (Option (Option Nat)) → Option (Option Nat)
  | [] => none
  | some code :: _ => some code
  | none :: rest => releaseFault rest

theorem release_fault_preserves_first_code (code : Option Nat)
    (rest : List (Option (Option Nat))) : releaseFault (some code :: rest) = some code := rfl

theorem release_fault_detects_failure_without_provider_code (rest : List (Option (Option Nat))) :
    releaseFault (some none :: rest) = some none := rfl

theorem release_fault_iff_cleanup_failed (results : List (Option (Option Nat))) :
    (releaseFault results).isSome = true ↔ ∃ code, some code ∈ results := by
  induction results with
  | nil => simp [releaseFault]
  | cons first remaining hypothesis =>
    cases first with
    | none => simpa [releaseFault] using hypothesis
    | some code =>
      exact ⟨fun _ => ⟨code, List.mem_cons_self⟩, fun _ => rfl⟩

end Smithers.WorkflowWatch
