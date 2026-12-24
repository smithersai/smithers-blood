import Std

namespace Smithers.MarkdownBinding

/-- `path_under_root` requires the root and a separator at the start of
    the recorded path. This POSIX model starts after splitting at the actual
    path separators. It assumes the scanner supplied normalized absolute paths
    and deliberately does not model filesystem resolution or symlinks. -/
def stripRoot : List Nat → List Nat → Option (List Nat)
  | [], path => some path
  | _ :: _, [] => none
  | root :: roots, head :: path => if root == head then stripRoot roots path else none

theorem same_root_keeps_the_remaining_location (root suffix : List Nat) :
    stripRoot root (root ++ suffix) = some suffix := by
  induction root with
  | nil => rfl
  | cons head rest inductionHypothesis => simp [stripRoot, inductionHypothesis]

theorem a_partially_matching_component_does_not_relocate
    (root head : Nat) (rootTail pathTail : List Nat) (different : root ≠ head) :
    stripRoot (root :: rootTail) (head :: pathTail) = none := by
  simp [stripRoot, different]

theorem equivalent_checkout_paths_share_the_relocated_location
    (first second suffix : List Nat) :
    stripRoot first (first ++ suffix) = stripRoot second (second ++ suffix) := by
  simp only [same_root_keeps_the_remaining_location]

/-- The declaration and execution identity hashes are treated as opaque
    values. This model proves the authorization check in `bind_markdown`,
    with no assumption about the hash implementation or collision resistance. -/
def permitsBinding (approved current : Nat) (fromModel invocable registered : Bool) : Bool :=
  (approved == current) && (!fromModel || invocable) && registered

theorem an_accepted_binding_uses_the_approved_execution_identity (approved current : Nat)
    (fromModel invocable registered : Bool)
    (accepted : permitsBinding approved current fromModel invocable registered = true) :
    approved = current := by
  have checked := (Bool.and_eq_true_iff.mp (Bool.and_eq_true_iff.mp accepted).1).1
  exact beq_iff_eq.mp checked

theorem a_model_only_binds_a_model_invocable_flow (approved current : Nat) (registered : Bool) :
    permitsBinding approved current true false registered = false := by
  simp [permitsBinding]

theorem an_unregistered_delegate_cannot_be_bound (approved current : Nat) (fromModel invocable : Bool) :
    permitsBinding approved current fromModel invocable false = false := by
  simp [permitsBinding]

/-- `choose_markdown_delegate` follows the recorded collaborators and uses
    the host agent only for an empty list or a model-backed multiple list. -/
def delegate (agent : Nat) (hasModel : Bool) (flows : List Nat) : Option Nat :=
  match flows with
  | [] => some agent
  | [flow] => some flow
  | _ => if hasModel then some agent else none

theorem a_single_delegate_is_selected_directly (agent flow : Nat) (hasModel : Bool) :
    delegate agent hasModel [flow] = some flow := rfl

theorem a_pure_prompt_uses_the_configured_agent (agent : Nat) (hasModel : Bool) :
    delegate agent hasModel [] = some agent := rfl

theorem multiple_collaborators_require_a_model (agent first second : Nat) (tail : List Nat) :
    delegate agent false (first :: second :: tail) = none := rfl

theorem a_model_with_multiple_collaborators_uses_the_agent (agent first second : Nat) (tail : List Nat) :
    delegate agent true (first :: second :: tail) = some agent := rfl

end Smithers.MarkdownBinding
