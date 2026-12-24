import Std

namespace Smithers.BoundChildPayload

/-- binding_destination permits at most 128 path components. A child
    destination must start with the exact JSON member payload. -/
def destination (path : List String) : Prop :=
  path.length ≤ 128 ∧ path.head? = some "payload"

theorem no_child_binding_can_replace_the_call_envelope : ¬ destination [] := by
  simp [destination]

theorem no_child_binding_can_replace_the_compiled_definition (tail : List String) :
    ¬ destination ("definition" :: tail) := by
  simp [destination]

theorem case_aliases_cannot_select_the_payload (tail : List String) :
    ¬ destination ("PAYLOAD" :: tail) := by
  simp [destination]

theorem the_payload_can_be_bound_as_a_whole : destination ["payload"] := by
  simp [destination]

theorem a_nested_payload_leaf_needs_the_existing_depth_budget (tail : List String) :
    destination ("payload" :: tail) ↔ tail.length + 1 ≤ 128 := by
  simp [destination]

/-- locate_bindings supplies valid disjoint null spans within the selected
    field. The whole call is parsed again after they have been filled. -/
structure Envelope where
  definition : String
  payload : String
  deriving DecidableEq

def materialize (call : Envelope) (resolved : Option String) : Option Envelope :=
  resolved.map (fun value => { call with payload := value })

theorem projected_values_leave_the_preflight_definition_intact
    (call : Envelope) (resolved : Option String) (actual : Envelope)
    (ready : materialize call resolved = some actual) :
    actual.definition = call.definition := by
  cases resolved <;> simp [materialize] at ready
  subst actual
  rfl

theorem missing_reference_cannot_launch_a_child (call : Envelope) :
    materialize call none = none := rfl

/-- prepare_child_launch derives identity from the regular parent, node and
    callee tuple plus the canonical payload. Assumes deterministic projection
    from the same committed predecessors and a stable compiled catalog. -/
def launch (digest : String → String → String → String → String)
    (parent node callee : String) (bound : Option Envelope) : Option String :=
  bound.map (fun call => digest parent node callee call.payload)

theorem identical_durable_predecessors_rederive_the_same_child
    (digest : String → String → String → String → String)
    (parent node callee : String) (call : Envelope) (before after : Option String)
    (replay : after = before) :
    launch digest parent node callee (materialize call after) =
    launch digest parent node callee (materialize call before) := by
  rw [replay]

theorem launched_child_uses_the_resolved_payload
    (digest : String → String → String → String → String)
    (parent node callee : String) (call : Envelope) (payload : String) :
    launch digest parent node callee (materialize call (some payload)) =
    some (digest parent node callee payload) := rfl

end Smithers.BoundChildPayload
