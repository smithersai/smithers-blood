import Std

namespace Smithers.AgentAuthorization

inductive Effect where
  | allow | ask | deny
  deriving DecidableEq

def priority : Effect → Nat
  | .allow => 0
  | .ask => 1
  | .deny => 2

/-- The wildcard branch of claim_verdict. Coverage and disjointness are
    determined conservatively by the native capability grammar. -/
def ruleUpdate (previous rule : Effect) (covers overlaps : Bool) : Effect :=
  if covers || (priority previous < priority rule && overlaps) then rule else previous

theorem partial_allow_never_grants (previous : Effect) (overlap : Bool) :
    ruleUpdate previous .allow false overlap = previous := by
  simp [ruleUpdate, priority]

theorem uncovered_rule_cannot_relax (previous rule : Effect) (overlap : Bool) :
    priority previous ≤ priority (ruleUpdate previous rule false overlap) := by
  unfold ruleUpdate
  split
  next selected =>
    simp only [Bool.false_or, Bool.and_eq_true, decide_eq_true_eq] at selected
    exact Nat.le_of_lt selected.1
  next refused => exact Nat.le_refl _

/-- Without a covering match, a sequence of rules can only preserve or
    strengthen the initial restriction, regardless of overlap. -/
theorem uncovered_rules_cannot_relax (previous : Effect) (rules : List (Effect × Bool)) :
    priority previous ≤
      priority (rules.foldl (fun state r => ruleUpdate state r.1 false r.2) previous) := by
  induction rules generalizing previous with
  | nil => exact Nat.le_refl _
  | cons rule rest ih =>
    exact Nat.le_trans (uncovered_rule_cannot_relax previous rule.1 rule.2) (ih _)

theorem complete_match_replaces_prior_effect (previous rule : Effect) (overlap : Bool) :
    ruleUpdate previous rule true overlap = rule := rfl

theorem disjoint_partial_rule_preserves_effect (previous rule : Effect) :
    ruleUpdate previous rule false false = previous := by
  simp [ruleUpdate]

theorem partial_ask_cannot_erase_denial (overlap : Bool) :
    ruleUpdate .deny .ask false overlap = .deny := by
  simp [ruleUpdate, priority]

inductive Decision where
  | authorized
  | needsApproval (claim : Nat)
  | denied (claim : Nat)
  deriving DecidableEq

/-- Corresponds to the claim order and first-ask cursor in authorize_claims.
    A parse refusal enters the list with the ask effect. -/
def decide (asked : Option Nat) : List (Nat × Effect) → Decision
  | [] => match asked with
    | some claim => .needsApproval claim
    | none => .authorized
  | (claim, .deny) :: _ => .denied claim
  | (claim, .ask) :: rest => decide (asked.or (some claim)) rest
  | (_, .allow) :: rest => decide asked rest

theorem first_denial_overrides_earlier_approval (asked : Option Nat) (claim : Nat) (rest : List (Nat × Effect)) :
    decide asked ((claim, .deny) :: rest) = .denied claim := rfl

theorem first_approval_preserved_without_later_denial (first later : Nat) :
    decide (some first) [(later, .ask)] = .needsApproval first := rfl

theorem denial_anywhere_refuses_call (asked : Option Nat) (claims : List (Nat × Effect))
    (claim : Nat) (denied : (claim, .deny) ∈ claims) : ∃ id, decide asked claims = .denied id := by
  induction claims generalizing asked with
  | nil => simp at denied
  | cons head rest hypothesis =>
    rcases head with ⟨headId, headEffect⟩
    cases headEffect with
    | deny => exact ⟨headId, rfl⟩
    | allow =>
      have later : (claim, .deny) ∈ rest := by simpa using denied
      exact hypothesis asked later
    | ask =>
      have later : (claim, .deny) ∈ rest := by simpa using denied
      exact hypothesis (asked.or (some headId)) later

theorem only_allowed_claims_authorize (claims : List (Nat × Effect))
    (granted : ∀ claim ∈ claims, claim.2 = .allow) : decide none claims = .authorized := by
  induction claims with
  | nil => rfl
  | cons head rest hypothesis =>
    rcases head with ⟨id, effect⟩
    have effectAllowed : effect = .allow := granted (id, effect) List.mem_cons_self
    subst effect
    exact hypothesis (fun claim present => granted claim (List.mem_cons_of_mem _ present))

/-- A filesystem restriction can match the original spelling or its
    lexical form. The matcher supplies a conservative overlap for each. -/
def overlap (written normalized : Bool) : Bool := written || normalized

theorem normalized_overlap_preserves_restriction (written : Bool) :
    ruleUpdate .allow .deny false (overlap written true) = .deny := by
  simp [overlap, ruleUpdate, priority]

/-- Whether a rule can update the private-network subset. The claim's other
    actions are folded independently. -/
def acceptsPrivateRule (selectorIsExact : Bool) (rule : Effect) : Bool :=
  selectorIsExact || (if rule = .allow then false else true)

def privateUpdate (prior : Effect) (rule : Bool × Effect) : Effect :=
  if acceptsPrivateRule rule.1 rule.2 then rule.2 else prior

theorem broad_allow_does_not_approve_private_network (prior : Effect) :
    privateUpdate prior (false, .allow) = prior := by rfl

theorem explicit_allow_can_approve_private_network (prior : Effect) :
    privateUpdate prior (true, .allow) = .allow := by rfl

theorem only_broad_rules_cannot_grant_private_network (rules : List Effect) (prior : Effect)
    (unapproved : prior ≠ .allow) :
    rules.foldl (fun state rule => privateUpdate state (false, rule)) prior ≠ .allow := by
  induction rules generalizing prior with
  | nil => exact unapproved
  | cons rule rest hypothesis =>
    apply hypothesis
    cases rule <;> simp [privateUpdate, acceptsPrivateRule, unapproved]

/-- The result on a multi-action claim is at least the private subset result. -/
def combine (general privateNet : Effect) : Effect :=
  if priority privateNet > priority general then privateNet else general

theorem combined_authority_requires_the_private_subset (general privateNet : Effect)
    (missing : privateNet ≠ .allow) : combine general privateNet ≠ .allow := by
  cases general <;> cases privateNet <;> simp_all [combine, priority]

end Smithers.AgentAuthorization
