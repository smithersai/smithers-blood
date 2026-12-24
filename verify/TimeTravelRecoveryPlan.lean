import Std
import Init.Omega

namespace Smithers.TimeTravelRecoveryPlan

inductive Evidence
  | phase
  | empty
  | exact (tail generation : Nat)
  | legacy (tail : Option Nat)

def evidence (laterPhase : Bool) (count : Nat) (tail generation : Option Nat) : Evidence :=
  if laterPhase then .phase
  else if count = 0 then .empty
  else match tail, generation with
    | some offset, some version => .exact offset version
    | _, _ => .legacy tail

def committed (info : Evidence) (suffix : Option Bool) (legacyHit exactHit : Bool) : Option Bool :=
  match info with
  | .phase => some true
  | .empty => some false
  | .exact _ _ => some exactHit
  | .legacy tail =>
    match suffix with
    | none => none
    | some live => some (!live && tail.isSome && legacyHit)

theorem a_commit_phase_beats_a_stale_or_empty_tail (count : Nat) (tail generation : Option Nat) :
    committed (evidence true count tail generation) none false false = some true := by
  simp [committed, evidence]

theorem an_empty_suffix_before_commit_is_uncommitted (tail generation : Option Nat) :
    committed (evidence false 0 tail generation) (some false) true true = some false := by
  simp [committed, evidence]

theorem exact_generation_evidence_survives_new_live_entries (tail generation : Nat) :
    committed (.exact tail generation) (some true) false true = some true := rfl

theorem a_wrong_generation_cannot_prove_commit (tail generation : Nat) :
    committed (.exact tail generation) (some false) true false = some false := rfl

theorem legacy_archive_evidence_requires_an_empty_live_suffix (tail : Nat) :
    committed (.legacy (some tail)) (some true) true false = some false := rfl

theorem empty_legacy_suffix_can_corroborate_the_tail (tail : Nat) :
    committed (.legacy (some tail)) (some false) true false = some true := rfl

theorem compacted_legacy_evidence_stays_indeterminate (tail : Option Nat) :
    committed (.legacy tail) none true true = none := rfl

inductive Route where
  | complete
  | rollback
  | advanced
  | unavailable
  deriving DecidableEq

def route (terminal : Bool) (committed suffix : Option Bool) : Route :=
  match committed with
  | none => .unavailable
  | some false => .rollback
  | some true =>
    if terminal then .complete
    else match suffix with
      | none => .unavailable
      | some true => .advanced
      | some false => .complete

theorem resumed_live_run_cannot_be_restored_to_old_frame :
    route false (some true) (some true) = .advanced := rfl

theorem resumed_terminal_run_can_resolve_its_audit_without_restoring_state :
    route true (some true) (some true) = .complete := rfl

theorem unknown_archive_evidence_has_no_mutating_route (terminal : Bool) (live : Option Bool) :
    route terminal none live = .unavailable := rfl

/-- resolve_terminal_rewind requires an observed terminal run and either
    committed evidence or a rollback with no compensation and no receipt.
    Pending child work is excluded from both branches. -/
def terminalSettlement (terminal : Bool) (done : Option Bool) (pending : Nat)
    (compensation receipt : Bool) : Bool :=
  terminal && pending == 0 &&
    match done with
    | some true => true
    | some false => !compensation && !receipt
    | none => false

theorem terminal_settlement_cannot_drop_pending_children (terminal : Bool) (done : Option Bool)
    (count : Nat) (compensation receipt : Bool) (positive : 0 < count) :
    terminalSettlement terminal done count compensation receipt = false := by
  simp [terminalSettlement, Nat.ne_of_gt positive]

theorem a_receipt_prevents_uncompensated_rollback (terminal compensation : Bool) :
    terminalSettlement terminal (some false) 0 compensation true = false := by
  simp [terminalSettlement]

theorem recorded_compensation_requires_external_rollback (terminal receipt : Bool) :
    terminalSettlement terminal (some false) 0 true receipt = false := by
  simp [terminalSettlement]

theorem a_nonterminal_run_cannot_be_resolved_by_the_terminal_path
    (done : Option Bool) (count : Nat) (compensation receipt : Bool) :
    terminalSettlement false done count compensation receipt = false := by
  simp [terminalSettlement]

end Smithers.TimeTravelRecoveryPlan
