import Std

namespace Smithers.WorkflowReference

inductive JsonAtom where
  | null | natural (value : Nat)
  deriving DecidableEq

/-- A decoded object's own data properties. The parser retains the last
    written spelling if an object contains a duplicated member. -/
def own (key : String) (written : List (String × JsonAtom)) : Option JsonAtom :=
  (written.reverse.find? (fun item => item.1 == key)).map Prod.snd

theorem an_absent_property_is_not_inherited (key : String) : own key [] = none := rfl

theorem explicitly_present_null_is_distinct_from_absence (key : String) :
    own key [(key, .null)] = some .null := by
  simp [own]

theorem the_last_matching_member_supplies_the_value
    (key : String) (earlier : List (String × JsonAtom)) (value : JsonAtom) :
    own key (earlier ++ [(key, value)]) = some value := by
  simp [own]

/-- prepare_reference validates that the input source is an admitted direct
    dependency, and resolve_action_input requires an available projection. -/
inductive Route where
  | reject | skip | dispatch (input : JsonAtom)
  deriving DecidableEq

def route (declared allowSkipped : Bool) (slot : Option (Option JsonAtom)) : Route :=
  if !declared then .reject
  else match slot with
    | none => if allowSkipped then .skip else .reject
    | some none => .reject
    | some (some value) => .dispatch value

theorem undeclared_sources_cannot_supply_action_input (allowSkipped : Bool) (slot : Option (Option JsonAtom)) :
    route false allowSkipped slot = .reject := rfl

theorem a_skipped_reference_never_dispatches_an_action : route true true none = .skip := rfl

theorem a_missing_property_never_dispatches_an_action (allowSkipped : Bool) :
    route true allowSkipped (some none) = .reject := rfl

theorem a_present_null_reaches_the_action_input (allowSkipped : Bool) :
    route true allowSkipped (some (some .null)) = .dispatch .null := rfl

end Smithers.WorkflowReference
