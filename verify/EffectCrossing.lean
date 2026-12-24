import Std

namespace Smithers.EffectCrossing

inductive Evidence where
  | absent
  | intended
  | succeeded
  | unknown
  deriving DecidableEq

structure State where
  running : Bool
  evidence : Evidence
  finished : Bool

def absent : State := ⟨false, .absent, false⟩

def pending : State := ⟨true, .intended, false⟩

/-- start_attempt publishes the running row and its intent through one transaction. -/
def admit (old : State) (fences started intent commit : Bool) : State :=
  if fences && started && intent && commit then pending else old

theorem admission_failure_preserves_prior (old : State) (fences started intent : Bool) :
    admit old fences started intent false = old := by
  simp [admit]

theorem intent_failure_prevents_admission (fences started commit : Bool) :
    admit absent fences started false commit = absent := by
  simp [admit]

theorem admission_acknowledgement_has_intent :
    (admit absent true true true true).evidence = .intended := rfl

/-- A handler result changes both the attempt and journal. An observation of uncertainty
    without a result appends only its terminal boundary. -/
inductive Exit where
  | succeeded
  | failed
  | interrupted

def transition : Exit → State
  | .succeeded => ⟨false, .succeeded, true⟩
  | .failed => ⟨false, .unknown, true⟩
  | .interrupted => ⟨true, .unknown, false⟩

/-- Both terminal lookups in finish_effect are represented by the absence of a prior
    terminal here. startExact includes the admitted attempt and intent receipts. -/
def publish (old : State) (action : Exit)
    (fences incumbent startExact newBoundary lifecycle commit : Bool) : State :=
  if old.running && decide (old.evidence = .intended) && fences && incumbent &&
      startExact && newBoundary && lifecycle && commit then transition action
  else old

theorem losing_either_fence_preserves_intent (action : Exit) (incumbent start fact lifecycle commit : Bool) :
    publish pending action false incumbent start fact lifecycle commit = pending := by
  simp [publish, pending]

theorem missing_intent_receipt_prevents_settlement
    (action : Exit) (fences incumbent fact lifecycle commit : Bool) :
    publish pending action fences incumbent false fact lifecycle commit = pending := by
  simp [publish, pending]

theorem missing_finish_rolls_back_terminal_fact
    (action : Exit) (fences incumbent start fact commit : Bool) :
    publish pending action fences incumbent start fact false commit = pending := by
  simp [publish, pending]

theorem successful_settlement_publishes_both :
    publish pending .succeeded true true true true true true = ⟨false, .succeeded, true⟩ := rfl

theorem failure_publishes_unknown :
    publish pending .failed true true true true true true = ⟨false, .unknown, true⟩ := rfl

theorem interrupted_crossing_leaves_attempt_running :
    publish pending .interrupted true true true true true true = ⟨true, .unknown, false⟩ := rfl

theorem terminal_cannot_be_replaced (first next : Exit) (fences incumbent start fact lifecycle commit : Bool) :
    publish (transition first) next fences incumbent start fact lifecycle commit = transition first := by
  cases first <;> simp [publish, transition]

end Smithers.EffectCrossing
