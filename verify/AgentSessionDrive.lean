import Std

namespace Smithers.AgentSessionDrive

inductive Outcome where
  | correctable | modelFailure | refusal | guestFailure | next | park | complete | exhausted
  deriving DecidableEq

inductive Instruction where
  | reask (attempt : Nat) | successor (frame : Nat) | stop
  deriving DecidableEq

/-- `drive_session` advances only a persisted successful frame. An in-frame
    correction keeps the cursor, and a parked frame needs a committed wake. -/
def decideTurn (frame attempt allowed : Nat) (outcome : Outcome) (woken : Bool) : Instruction :=
  match outcome with
  | .correctable => if attempt < allowed then .reask (attempt + 1) else .stop
  | .next => .successor (frame + 1)
  | .park => if woken then .successor (frame + 1) else .stop
  | _ => .stop

theorem correctable_reply_reasks_same_frame (frame attempt allowed : Nat) (woken : Bool) (room : attempt < allowed) :
    decideTurn frame attempt allowed .correctable woken = .reask (attempt + 1) := by simp [decideTurn, room]

theorem no_automatic_retry_after_provider_failure (frame attempt allowed : Nat) (woken : Bool) :
    decideTurn frame attempt allowed .modelFailure woken = .stop := rfl

theorem refusal_is_never_reasked (frame attempt allowed : Nat) (woken : Bool) :
    decideTurn frame attempt allowed .refusal woken = .stop := rfl

theorem budget_limits_reasks (frame attempt allowed : Nat) (woken : Bool) (used : allowed ≤ attempt) :
    decideTurn frame attempt allowed .correctable woken = .stop := by simp [decideTurn, Nat.not_lt_of_ge used]

theorem guest_failure_cannot_advance (frame attempt allowed : Nat) (woken : Bool) :
    decideTurn frame attempt allowed .guestFailure woken = .stop := rfl

theorem persisted_park_waits_for_wake (frame attempt allowed : Nat) :
    decideTurn frame attempt allowed .park false = .stop := rfl

theorem wake_continues_at_the_next_frame (frame attempt allowed : Nat) :
    decideTurn frame attempt allowed .park true = .successor (frame + 1) := rfl

theorem ordinarily_successful_frame_advances_one (frame attempt allowed : Nat) (woken : Bool) :
    decideTurn frame attempt allowed .next woken = .successor (frame + 1) := rfl

theorem completed_drive_stops (frame attempt allowed : Nat) (woken : Bool) :
    decideTurn frame attempt allowed .complete woken = .stop := rfl

theorem exhausted_drive_stops (frame attempt allowed : Nat) (woken : Bool) :
    decideTurn frame attempt allowed .exhausted woken = .stop := rfl

theorem no_instruction_skips_a_frame (frame attempt allowed next : Nat) (outcome : Outcome) (woken : Bool)
    (h : decideTurn frame attempt allowed outcome woken = .successor next) : next = frame + 1 := by
  cases outcome <;> simp [decideTurn] at h
  · split at h <;> contradiction
  · exact h.symm
  · split at h
    · exact (Instruction.successor.inj h).symm
    · contradiction

/-- The echo implementation rounds the two cuts toward shorter UTF-8 ranges.
    This arithmetic model assumes those cuts are valid scalar boundaries. -/
def clippedBytes (head marker tail : Nat) : Nat := head + marker + tail

theorem rounded_echo_fits_the_budget (budget head marker tail : Nat) (usable : marker ≤ budget)
    (h : head ≤ (budget - marker) / 2) (t : tail ≤ (budget - marker) / 2) :
    clippedBytes head marker tail ≤ budget := by
  unfold clippedBytes
  omega

/-- History entries have measured positive byte sizes. `append_drive_history`
    removes entries from the front until both remaining quantities fit. -/
def historyAdmits (bytes entries next byteLimit entryLimit : Nat) : Prop :=
  bytes ≤ byteLimit ∧ next ≤ byteLimit - bytes ∧ entries < entryLimit

theorem appended_history_respects_the_byte_limit (bytes entries next byteLimit entryLimit : Nat)
    (h : historyAdmits bytes entries next byteLimit entryLimit) : bytes + next ≤ byteLimit := by
  unfold historyAdmits at h
  omega

theorem appended_history_respects_the_entry_limit (bytes entries next byteLimit entryLimit : Nat)
    (h : historyAdmits bytes entries next byteLimit entryLimit) : entries + 1 ≤ entryLimit := by
  exact h.2.2

theorem trimming_history_keeps_retained_order {A : Type} (history : List A) (trim : Nat) (current : A) :
    (history.drop trim ++ [current]).drop (history.drop trim).length = [current] := by simp

/-- The preceding decideTurn models the correction allowance in isolation.
    drive_session also has eight durable attempt slots per frame. A recorded
    retryable provider failure is retried on explicit resume only. An expired
    issue has no recorded error to return. Neither consumes a correction. -/
inductive FailureStep where
  | again (ordinal corrections : Nat)
  | ready (frame : Nat) (error : String) (exhausted : Option Bool)
  | closed

/-- Only the failure branches of drive_session. None means ModelAttemptExpired.
    retryOnResume and correctable represent the retained transport decision
    and reask_note's content checks respectively. Successful frames follow
    decideTurn and do not set modelAttemptsExhausted. -/
def failureStep (frame attempt corrections allowed : Nat) (error : Option String)
    (retryOnResume correctable : Bool) : FailureStep :=
  match error with
  | none => if attempt + 1 ≥ 8 then .closed else .again (attempt + 1) corrections
  | some code =>
    if attempt + 1 < 8 ∧ retryOnResume = true then .again (attempt + 1) corrections
    else if attempt + 1 < 8 ∧ correctable = true ∧ corrections < allowed then
      .again (attempt + 1) (corrections + 1)
    else .ready frame code (if attempt + 1 = 8 then some true else none)

theorem no_failure_path_can_issue_a_ninth_attempt (frame attempt corrections allowed next used : Nat)
    (error : Option String) (retry correctable : Bool)
    (again : failureStep frame attempt corrections allowed error retry correctable = .again next used) :
    next = attempt + 1 ∧ next < 8 ∧ (used = corrections ∨ used = corrections + 1 ∧ used ≤ allowed) := by
  cases error <;> simp only [failureStep] at again <;> split at again
  · contradiction
  · cases again
    omega
  · cases again
    omega
  · split at again
    · cases again
      omega
    · contradiction

theorem only_the_last_recorded_failure_signals_exhaustion (frame attempt corrections allowed : Nat)
    (code : String) (retry correctable : Bool) :
    failureStep frame attempt corrections allowed (some code) retry correctable =
      .ready frame code (some true) ↔ attempt = 7 := by
  simp only [failureStep]
  split
  · simp
    omega
  · split
    · simp
      omega
    · split <;> simp_all <;> omega

theorem depleting_reasks_alone_leaves_the_signal_absent (frame attempt corrections allowed : Nat)
    (code : String) (room : attempt + 1 < 8) (used : allowed ≤ corrections) :
    failureStep frame attempt corrections allowed (some code) false true =
      .ready frame code none := by
  simp [failureStep, Nat.not_lt_of_ge used, Nat.ne_of_lt room]

theorem a_final_expired_issue_closes_without_a_model_result (frame corrections allowed : Nat)
    (retry correctable : Bool) :
    failureStep frame 7 corrections allowed none retry correctable = .closed := rfl

end Smithers.AgentSessionDrive
