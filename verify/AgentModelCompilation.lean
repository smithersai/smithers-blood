import Std

namespace Smithers.AgentModelCompilation

inductive Check where
  | pending | validated (digest : Nat) | compileFailed (digest : Nat)
  deriving DecidableEq

inductive Authored where
  | absent | issued | rejected | accepted (digest : Nat)
  deriving DecidableEq

/-- New frame reservations compare both the model source and compiler source.
    Existing immutable pins are checked independently by the journal. -/
def allowsNewFrame (model : Authored) (compiler : Check) (digest : Nat) : Prop :=
  model = .absent ∨ (model = .accepted digest ∧ compiler = .validated digest)

def canCorrect (model : Authored) (compiler : Check) : Prop :=
  ∃ digest, model = .accepted digest ∧ compiler = .compileFailed digest

/-- `compile_evidence_in` only commits a result for the current accepted
    attempt. The first result remains the audit evidence for that attempt. -/
def record (current : Check) (latest target : Nat) (proposal : Check) (committed : Bool) : Check :=
  if current = .pending ∧ latest = target ∧ committed = true then proposal else current

theorem accepted_authoring_without_compilation_cannot_start (digest : Nat) :
    ¬ allowsNewFrame (.accepted digest) .pending digest := by simp [allowsNewFrame]

theorem compiler_rejection_cannot_start_the_cell (digest : Nat) :
    ¬ allowsNewFrame (.accepted digest) (.compileFailed digest) digest := by simp [allowsNewFrame]

theorem compiler_digest_has_to_equal_model_source (model compiled requested : Nat)
    (h : allowsNewFrame (.accepted model) (.validated compiled) requested) :
    model = requested ∧ compiled = requested := by simpa [allowsNewFrame] using h

theorem validated_authored_source_can_start (digest : Nat) :
    allowsNewFrame (.accepted digest) (.validated digest) digest := Or.inr ⟨rfl, rfl⟩

theorem legacy_unmodeled_frames_keep_their_gate (digest : Nat) :
    allowsNewFrame .absent .pending digest := Or.inl rfl

theorem rollback_cannot_create_compile_evidence (latest target : Nat) (current proposal : Check) :
    record current latest target proposal false = current := by simp [record]

theorem late_compiler_write_is_fenced (latest target : Nat) (current proposal : Check) (h : latest ≠ target) :
    record current latest target proposal true = current := by simp [record, h]

theorem same_attempt_commits_its_first_compiler_observation (target : Nat) (proposal : Check) :
    record .pending target target proposal true = proposal := by simp [record]

theorem a_compile_receipt_is_immutable (latest target : Nat) (current proposal : Check) (committed : Bool)
    (h : current ≠ .pending) : record current latest target proposal committed = current := by simp [record, h]

theorem rejection_of_the_authored_source_permits_in_frame_correction (digest : Nat) :
    canCorrect (.accepted digest) (.compileFailed digest) := ⟨digest, rfl, rfl⟩

theorem vanished_compiler_does_not_authorize_replacement (digest : Nat) :
    ¬ canCorrect (.accepted digest) .pending := by simp [canCorrect]

theorem successful_compiler_does_not_authorize_replacement (digest : Nat) :
    ¬ canCorrect (.accepted digest) (.validated digest) := by simp [canCorrect]

theorem unrelated_compiler_error_does_not_authorize_replacement (authored compiled : Nat) (h : authored ≠ compiled) :
    ¬ canCorrect (.accepted authored) (.compileFailed compiled) := by
  simp [canCorrect, Ne.symm h]

end Smithers.AgentModelCompilation
