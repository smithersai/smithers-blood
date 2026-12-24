import Std

namespace Smithers.EffectBoundary

inductive Merge where
  | duplicate | advance | conflict

/-- Models `merge_route` after journal sequence sorting and normalization. -/
def merge (identity sameSeq priorIntended nextIntended exact : Bool) : Merge :=
  if !identity then .conflict
  else if sameSeq then if exact then .duplicate else .conflict
  else if priorIntended && !nextIntended then .advance else .conflict

theorem changed_identity_is_refused (sameSeq priorIntended nextIntended exact : Bool) :
    merge false sameSeq priorIntended nextIntended exact = .conflict := rfl

theorem same_sequence_requires_exact_record (priorIntended nextIntended : Bool) :
    merge true true priorIntended nextIntended false = .conflict := rfl

theorem exact_record_keeps_current (priorIntended nextIntended : Bool) :
    merge true true priorIntended nextIntended true = .duplicate := rfl

theorem terminal_cannot_be_reopened (nextIntended exact : Bool) :
    merge true false false nextIntended exact = .conflict := rfl

theorem two_intents_conflict (exact : Bool) : merge true false true true exact = .conflict := rfl

theorem one_terminal_may_advance (exact : Bool) : merge true false true false exact = .advance := rfl

end Smithers.EffectBoundary
