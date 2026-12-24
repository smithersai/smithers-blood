import Std

namespace Smithers.WorkflowActionContract

structure Attestation where
  version : String
  digest : Option String
  replayable : Bool
  outsideEffect : Bool
  deriving DecidableEq

/-- contract_matches checks key framing first, then the exact pair attested by
    the injected action description and the native replayability flags. -/
def matchesContract (version digest : String) (properKey : Bool) (declared : Attestation) :
    Prop :=
  properKey = true ∧ declared.version = version ∧ declared.digest = some digest ∧
  declared.replayable = true ∧ declared.outsideEffect = false

theorem framing_is_required (version digest : String) (declared : Attestation) :
    ¬ matchesContract version digest false declared := by
  simp [matchesContract]

theorem a_schema_change_refuses_even_with_an_equal_version (version digest changed : String)
    (different : changed ≠ digest) :
    ¬ matchesContract version digest true ⟨version, some changed, true, false⟩ := by
  simp [matchesContract, different]

theorem a_version_change_refuses_even_with_an_equal_schema (version changed digest : String)
    (different : changed ≠ version) :
    ¬ matchesContract version digest true ⟨changed, some digest, true, false⟩ := by
  simp [matchesContract, different]

theorem an_unattested_host_cannot_admit_the_imported_action (version digest : String) :
    ¬ matchesContract version digest true ⟨version, none, true, false⟩ := by
  simp [matchesContract]

theorem an_effectful_handler_is_refused_even_when_its_contract_is_equal (version digest : String) :
    ¬ matchesContract version digest true ⟨version, some digest, true, true⟩ := by
  simp [matchesContract]

theorem an_irreversible_handler_cannot_replace_a_replayable_handler (version digest : String) :
    ¬ matchesContract version digest true ⟨version, some digest, false, false⟩ := by
  simp [matchesContract]

theorem exact_replayable_registration_admits_the_contract (version digest : String) :
    matchesContract version digest true ⟨version, some digest, true, false⟩ := by
  simp [matchesContract]

/-- prepare_at_depth leaves host-only attestation evidence out of the
    serialized declaration. The projected step already pins its own contract
    in Definition, so adding a runtime attestation leaves old keys intact. -/
def keyDeclaration (declared : Attestation) : String × Bool × Bool :=
  (declared.version, declared.replayable, declared.outsideEffect)

theorem adding_attestation_preserves_the_legacy_declaration_preimage
    (version digest : String) (replayable effect : Bool) :
    keyDeclaration ⟨version, none, replayable, effect⟩ =
    keyDeclaration ⟨version, some digest, replayable, effect⟩ := rfl

end Smithers.WorkflowActionContract
