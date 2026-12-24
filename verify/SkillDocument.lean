import Std

namespace Smithers.SkillDocument

/-- `is_skill_name` maps ASCII letters and digits to `word`, hyphens to
    `hyphen`, and all other input to `other`. Each step stores whether
    the next character must start a word. -/
inductive Token
  | word | hyphen | other
  deriving DecidableEq

def validRest : Bool → List Token → Bool
  | needWord, [] => !needWord
  | _, .word :: tail => validRest false tail
  | true, .hyphen :: _ => false
  | false, .hyphen :: tail => validRest true tail
  | _, .other :: _ => false

def validName (tokens : List Token) : Bool := decide (tokens.length ≤ 64) && validRest true tokens

theorem empty_name_is_rejected : validName [] = false := rfl

theorem leading_hyphen_is_rejected (tokens : List Token) : validName (.hyphen :: tokens) = false := by
  simp [validName, validRest]

theorem doubled_hyphen_does_not_continue_a_word (tokens : List Token) :
    validRest false (.hyphen :: .hyphen :: tokens) = false := rfl

theorem name_cannot_end_after_a_separator : validRest true [] = false := rfl

theorem invalid_byte_is_rejected_in_either_state (needWord : Bool) (tokens : List Token) :
    validRest needWord (.other :: tokens) = false := by cases needWord <;> rfl

theorem admitted_name_is_at_most_sixty_four_characters (tokens : List Token) (ok : validName tokens = true) :
    tokens.length ≤ 64 := by
  exact of_decide_eq_true (Bool.and_eq_true_iff.mp ok).1

/-- `yaml_value` charges expanded nodes and bytes against one shared
    budget. This models the accounting after the parser exposes a resolved
    node and its scalar bytes. -/
structure Budget where
  nodes : Nat
  bytes : Nat

def expand (budget : Budget) (cost : Nat) : Option Budget :=
  if budget.nodes > 0 ∧ cost ≤ budget.bytes
  then some ⟨budget.nodes - 1, budget.bytes - cost⟩ else none

theorem expansion_consumes_a_node_and_never_increases_byte_budget
    (budget next : Budget) (cost : Nat) (accepted : expand budget cost = some next) :
    next.nodes < budget.nodes ∧ next.bytes ≤ budget.bytes := by
  unfold expand at accepted
  split at accepted
  · rename_i available
    obtain rfl := Option.some.inj accepted
    exact ⟨Nat.sub_lt available.1 (by decide), Nat.sub_le _ _⟩
  · contradiction

theorem expansion_refuses_exhausted_node_budget (bytes cost : Nat) :
    expand ⟨0, bytes⟩ cost = none := by simp [expand]

/-- Mapping construction runs this admission before inserting keys at
    every depth. YAML's decoded key text is used for the comparison. -/
def keyAllowed (key : String) : Bool :=
  decide (key ≠ "__proto__" ∧ key ≠ "constructor" ∧ key ≠ "prototype")

theorem reserved_keys_cannot_be_inserted :
    keyAllowed "__proto__" = false ∧ keyAllowed "constructor" = false ∧ keyAllowed "prototype" = false := by decide

end Smithers.SkillDocument
