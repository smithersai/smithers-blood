import Std

namespace Smithers.RunMetadata

/-- A stored owner or claim is entirely absent or carries an identity and timestamp. -/
def absent (host pid nonce timestamp : Bool) : Prop :=
  host = false ∧ pid = false ∧ nonce = false ∧ timestamp = false

def complete (host pid nonce timestamp : Bool) : Prop :=
  host = true ∧ pid = true ∧ nonce = true ∧ timestamp = true

def admitted (running host pid nonce timestamp : Bool) : Prop :=
  (absent host pid nonce timestamp ∨ complete host pid nonce timestamp) ∧ (running = true ↔ host = true)

theorem running_requires_complete (guard : admitted true host pid nonce timestamp) :
    complete host pid nonce timestamp := by
  obtain ⟨none | all, status⟩ := guard
  · have existsOwner := status.mp rfl
    simp [absent, existsOwner] at none
  · exact all

theorem nonrunning_has_no_owner (guard : admitted false host pid nonce timestamp) :
    absent host pid nonce timestamp := by
  obtain ⟨none | all, status⟩ := guard
  · exact none
  · have owner := all.1
    have impossible := status.mpr owner
    contradiction

theorem uniform_tuple_iff :
    (absent host pid nonce timestamp ∨ complete host pid nonce timestamp) ↔
      host = pid ∧ pid = nonce ∧ nonce = timestamp := by
  cases host <;> cases pid <;> cases nonce <;> cases timestamp <;> simp [absent, complete]

theorem partial_tuple_refused (h : host ≠ pid ∨ pid ≠ nonce ∨ nonce ≠ timestamp) :
    ¬(absent host pid nonce timestamp ∨ complete host pid nonce timestamp) := by
  intro tuple
  obtain ⟨a, b, c⟩ := uniform_tuple_iff.mp tuple
  rcases h with first | second | third
  · exact first a
  · exact second b
  · exact third c

/-- A UTF-8 scalar costs at most three bytes per UTF-16 code unit. -/
theorem identifier_byte_prefilter (scalars : List (Nat × Nat))
    (validWidths : ∀ p ∈ scalars, p.1 ≤ 3 * p.2)
    (within : (scalars.map Prod.snd).sum ≤ 1024) :
    (scalars.map Prod.fst).sum ≤ 3072 := by
  have bounded : (scalars.map Prod.fst).sum ≤ 3 * (scalars.map Prod.snd).sum := by
    clear within
    induction scalars with
    | nil => simp
    | cons scalar rest prior =>
      have headWidth := validWidths scalar (by simp)
      have tail := prior (fun p hp => validWidths p (List.mem_cons_of_mem scalar hp))
      simp only [List.map_cons, List.sum_cons]
      omega
  omega

theorem lookahead_bound (limit : Nat) (admittedLimit : 1 ≤ limit ∧ limit ≤ 200) :
    2 ≤ limit + 1 ∧ limit + 1 ≤ 201 := by
  omega

#print axioms running_requires_complete
#print axioms nonrunning_has_no_owner
#print axioms uniform_tuple_iff
#print axioms partial_tuple_refused
#print axioms identifier_byte_prefilter
#print axioms lookahead_bound

end Smithers.RunMetadata
