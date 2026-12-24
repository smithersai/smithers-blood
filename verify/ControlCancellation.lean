import Std

namespace Smithers.ControlCancellation

inductive Source where
  | control
  | cascade
  | engine
  deriving DecidableEq

structure Result where
  source : Source
  requestedAt : Nat
  ancestor : Option Nat := none
  actor : Option Nat := none
  deriving DecidableEq

/-- Per-ancestor step in `attribute_cancel`. An older accepted cause tightens the cutoff. -/
def eligible (cutoff observed : Nat) : Bool := decide (observed ≤ cutoff)

def cutoffAfter (cutoff observed : Nat) : Nat :=
  if eligible cutoff observed then observed else cutoff

theorem evidence_later_than_the_cutoff_is_not_causal (cutoff observed : Nat) (late : cutoff < observed) :
    eligible cutoff observed = false := by
  simp [eligible, Nat.not_le.mpr late]

theorem equal_time_can_be_causal (stamp : Nat) : eligible stamp stamp = true := by
  simp [eligible]

theorem examining_ancestors_never_increases_the_cutoff (cutoff observed : Nat) :
    cutoffAfter cutoff observed ≤ cutoff := by
  unfold cutoffAfter
  split
  · simp_all [eligible]
  · exact Nat.le_refl _

/-- An attributed request on this run outranks every ancestor. -/
def result (ownRequest : Option (Nat × Option Nat)) (requestedAt : Nat)
    (nearest inheritedActor : Option Nat) : Result :=
  match ownRequest with
  | some (stamp, actor) => ⟨.control, stamp, none, actor⟩
  | none =>
    match nearest with
    | some parent => ⟨.cascade, requestedAt, some parent, inheritedActor⟩
    | none => ⟨.engine, requestedAt, none, none⟩

theorem a_direct_request_wins (stamp requestedAt : Nat) (actor nearest inheritedActor : Option Nat) :
    result (some (stamp, actor)) requestedAt nearest inheritedActor = ⟨.control, stamp, none, actor⟩ := rfl

theorem cascade_keeps_the_requested_time_and_nearest_cause (stamp parent : Nat) (actor : Option Nat) :
    result none stamp (some parent) actor = ⟨.cascade, stamp, some parent, actor⟩ := rfl

theorem an_engine_cancellation_never_inherits_an_actor (stamp : Nat) (actor : Option Nat) :
    result none stamp none actor = ⟨.engine, stamp, none, none⟩ := rfl

theorem time_zero_is_evidence (earliest : Option Nat) (zero : earliest = some 0) :
    earliest.isSome = true := by
  simp [zero]

end Smithers.ControlCancellation
