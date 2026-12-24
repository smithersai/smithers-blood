import Std

namespace Smithers.PermissionPolicy

inductive Effect where
  | allow | ask | deny
  deriving DecidableEq

/-- The polarity used by matched, for validated textual and lexical forms. -/
def selected (effect : Effect) (literal : Bool) (normalized : Option Bool) : Bool :=
  match normalized with
  | none => literal
  | some alternate => if effect = .allow then literal && alternate else literal || alternate

theorem allow_requires_both_forms (literal alternate : Bool) :
    selected .allow literal (some alternate) = true ↔ literal = true ∧ alternate = true := by
  simp [selected]

theorem denial_matches_either_form (literal alternate : Bool) :
    selected .deny literal (some alternate) = true ↔ literal = true ∨ alternate = true := by
  simp [selected]

theorem question_matches_either_form (literal alternate : Bool) :
    selected .ask literal (some alternate) = true ↔ literal = true ∨ alternate = true := by
  simp [selected]

/-- The private-network exception in applicable. "Exact" refers to the
    action selector and does not change the resource matcher. -/
def applicable (effect : Effect) (covers privateNetwork exact : Bool) : Bool :=
  covers && !(decide (effect = .allow) && privateNetwork && !exact)

theorem private_network_requires_an_exact_allow (covers : Bool) :
    applicable .allow covers true false = false := by
  simp [applicable]

theorem private_network_preserves_wildcard_denial (covers exact : Bool) :
    applicable .deny covers true exact = covers := by
  simp [applicable]

/-- The folds in evaluate_rules and final_effect after input validation. -/
def update (last : Effect) (rule : Effect × Bool) : Effect :=
  if rule.2 then rule.1 else last

def endPolicy (configured last : Effect) : Effect :=
  if configured = .deny then .deny else last

theorem matching_rule_replaces_last (last rule : Effect) :
    update last (rule, true) = rule := rfl

theorem unmatched_rule_preserves_last (last rule : Effect) :
    update last (rule, false) = last := rfl

theorem last_configured_match_can_replace_earlier_denial :
    [(Effect.deny, true), (.allow, true)].foldl update .ask = .allow := rfl

def decidePolicy (validForms budgetAvailable : Bool) (configured last : Effect) : Effect :=
  if !validForms || !budgetAvailable then .deny else endPolicy configured last

theorem invalid_path_denied (budget : Bool) (configured last : Effect) :
    decidePolicy false budget configured last = .deny := rfl

theorem exhausted_budget_denied (valid : Bool) (configured last : Effect) :
    decidePolicy valid false configured last = .deny := by
  simp [decidePolicy]

theorem configured_denial_vetoes_later_rules (valid budget : Bool) (last : Effect) :
    decidePolicy valid budget .deny last = .deny := by
  cases valid <;> cases budget <;> rfl

/-- A successful search step advances the selector. A fallback can reset it,
    so its retained star's resource offset is the high component of this rank. -/
def rank (patternUnits fallback selector : Nat) : Nat :=
  (patternUnits + 1) * fallback + selector

theorem ordinary_glob_step_advances (patternUnits start selector : Nat) :
    rank patternUnits start selector < rank patternUnits start (selector + 1) := by
  simp [rank]

theorem new_star_advances (patternUnits start position selector : Nat) (reached : start ≤ position) :
    rank patternUnits start selector < rank patternUnits position (selector + 1) := by
  have monotone := Nat.mul_le_mul_left (patternUnits + 1) reached
  unfold rank
  omega

theorem fallback_advances_even_if_selector_resets (patternUnits start selector reset : Nat)
    (withinSelector : selector ≤ patternUnits) :
    rank patternUnits start selector < rank patternUnits (start + 1) reset := by
  simp only [rank, Nat.mul_succ]
  omega

theorem rank_bounded_by_input_sizes (patternUnits resourceUnits start selector : Nat)
    (validStart : start ≤ resourceUnits) (validSelector : selector ≤ patternUnits) :
    rank patternUnits start selector ≤ rank patternUnits resourceUnits patternUnits := by
  have monotone := Nat.mul_le_mul_left (patternUnits + 1) validStart
  unfold rank
  omega

/-- Clamping the form count and two-pass command syntax keeps the largest
    charged pair inside the unsigned arithmetic range. -/
theorem work_charge_fits_u64 (pattern resource alternate : Nat) (p : pattern ≤ 4096)
    (r : resource ≤ 4096) (a : alternate ≤ 4096) :
    (1 + pattern + resource + alternate) * 2 + pattern * (resource + alternate) * 2 < 2 ^ 64 := by
  have textSize : resource + alternate ≤ 8192 := by omega
  have product : pattern * (resource + alternate) ≤ 4096 * 8192 := Nat.mul_le_mul p textSize
  omega

end Smithers.PermissionPolicy
