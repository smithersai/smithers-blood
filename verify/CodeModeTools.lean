import Std

namespace Smithers.CodeModeTools

inductive Stream where
  | waiting
  | ready
  | compileFailed
  | unknown
  deriving DecidableEq

inductive Line where
  | readiness
  | compilationFailure
  | other

/-- process_guest_line handles startup only at the first complete line. -/
def header : Stream → Line → Stream
  | .waiting, .readiness => .ready
  | .waiting, .compilationFailure => .compileFailed
  | .waiting, .other => .unknown
  | state, _ => state

theorem compile_failure_cannot_enable_tools (line : Line) :
    header .compileFailed line = .compileFailed := by
  cases line <;> rfl

theorem unknown_header_cannot_enable_tools (line : Line) :
    header (header .waiting .other) line = .unknown := by
  cases line <;> rfl

/-- is_allowed uses full equality against the catalog, after name validation. -/
def granted (catalog : List String) (flow : String) (valid : Bool) : Bool :=
  valid && catalog.contains flow

theorem missing_catalog_denies_all (flow : String) (valid : Bool) :
    granted [] flow valid = false := by
  simp [granted]

theorem malformed_name_has_no_grant (catalog : List String) (flow : String) :
    granted catalog flow false = false := rfl

/-- A host operation is reached only through a complete decoded request in a ready stream,
    with an open deadline and one of the 16 slots. Denials may still send an error reply. -/
def invoke (state : Stream) (complete decoded allowed : Bool) (ordinal remaining : Nat) : Bool :=
  decide (state = .ready) && complete && decoded && decide (ordinal < 16) && decide (remaining > 0) && allowed

theorem compilation_output_has_no_tool_authority (complete decoded allowed : Bool) (ordinal remaining : Nat) :
    invoke .compileFailed complete decoded allowed ordinal remaining = false := rfl

theorem incomplete_request_never_invokes (state : Stream) (decoded allowed : Bool) (ordinal remaining : Nat) :
    invoke state false decoded allowed ordinal remaining = false := by
  simp [invoke]

theorem rejected_request_never_invokes (state : Stream) (complete allowed : Bool) (ordinal remaining : Nat) :
    invoke state complete false allowed ordinal remaining = false := by
  simp [invoke]

theorem denied_request_never_invokes (state : Stream) (complete decoded : Bool) (ordinal remaining : Nat) :
    invoke state complete decoded false ordinal remaining = false := by
  simp [invoke]

theorem exhausted_count_never_invokes (state : Stream) (complete decoded allowed : Bool)
    (ordinal remaining : Nat) (bound : 16 ≤ ordinal) :
    invoke state complete decoded allowed ordinal remaining = false := by
  simp [invoke, Nat.not_lt.mpr bound]

theorem expired_deadline_never_invokes (state : Stream) (complete decoded allowed : Bool) (ordinal : Nat) :
    invoke state complete decoded allowed ordinal 0 = false := by
  simp [invoke]

theorem admitted_slot_has_a_unique_next_ordinal (ordinal : Nat) (admitted : invoke .ready true true true ordinal 1 = true) :
    ordinal + 1 ≤ 16 := by
  have bound : ordinal < 16 := by simpa [invoke] using admitted
  omega

end Smithers.CodeModeTools
