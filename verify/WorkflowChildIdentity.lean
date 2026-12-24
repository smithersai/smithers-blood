import Std

namespace Smithers.WorkflowChildIdentity

/-- The UTF-8 JSON codec is modeled by a list of typed string fields. The
    inner payload key and outer digest are deterministic functions supplied
    by the production codec and injected digest service. -/
def tuple (parent node callee payloadKey : String) : List String :=
  [parent, node, callee, payloadKey]

def childId (digester : List String → String) (payloadKey : String → String)
    (parent node callee canonicalPayload : String) : String :=
  digester (tuple parent node callee (payloadKey canonicalPayload))

theorem parent_and_node_frames_are_separate (p₁ p₂ n₁ n₂ callee payload : String)
    (same : tuple p₁ n₁ callee payload = tuple p₂ n₂ callee payload) :
    p₁ = p₂ ∧ n₁ = n₂ := by
  simp [tuple] at same
  exact same

theorem callee_and_payload_frames_are_separate (parent node c₁ c₂ k₁ k₂ : String)
    (same : tuple parent node c₁ k₁ = tuple parent node c₂ k₂) :
    c₁ = c₂ ∧ k₁ = k₂ := by
  simp [tuple] at same
  exact same

theorem identical_canonical_payload_reuses_child_id (digest : List String → String)
    (payloadKey : String → String) (parent node callee a b : String) (equal : a = b) :
    childId digest payloadKey parent node callee a = childId digest payloadKey parent node callee b := by
  rw [equal]

theorem child_address_keeps_parent_first (parent node callee input : String) :
    (tuple parent node callee input).head? = some parent := by
  rfl

end Smithers.WorkflowChildIdentity
