import Std

namespace Smithers.CatalogBudget

/-- Mathematical reference for the guards in `smithers.catalog.reserve`. -/
def admits (events used maxEvents maxBytes size : Nat) : Prop :=
  used ≤ maxBytes ∧ size < maxBytes - used ∧ events < maxEvents

/-- Each accepted value charges its serialized bytes and one NDJSON delimiter. -/
theorem admits_iff (events used maxEvents maxBytes size : Nat) :
    admits events used maxEvents maxBytes size ↔
      used + size + 1 ≤ maxBytes ∧ events + 1 ≤ maxEvents := by
  unfold admits
  omega

/-- Every intermediate addition on the successful path fits its machine word. -/
theorem admitted_u64_additions (events used maxEvents maxBytes size : Nat)
    (h : admits events used maxEvents maxBytes size)
    (he : maxEvents < 2 ^ 64) (hb : maxBytes < 2 ^ 64) :
    size + 1 < 2 ^ 64 ∧ used + (size + 1) < 2 ^ 64 ∧ events + 1 < 2 ^ 64 := by
  have bounded := (admits_iff events used maxEvents maxBytes size).mp h
  omega

/-- Finite lists admitted one element at a time obey both aggregate budgets. -/
theorem reachable (sizes : List Nat) (events used maxEvents maxBytes : Nat)
    (he : events ≤ maxEvents) (hb : used ≤ maxBytes)
    (step : ∀ i, i < sizes.length →
      admits (events + i) (used + ((sizes.take i).map (· + 1)).sum)
        maxEvents maxBytes sizes[i]!) :
    events + sizes.length ≤ maxEvents ∧
      used + (sizes.map (· + 1)).sum ≤ maxBytes := by
  cases sizes using List.rec with
  | nil => simpa using And.intro he hb
  | cons size rest =>
    have h := (admits_iff events used maxEvents maxBytes size).mp (by simpa using step 0 (by simp))
    have tail_step : ∀ i, i < rest.length →
        admits (events + 1 + i) (used + size + 1 + ((rest.take i).map (· + 1)).sum)
          maxEvents maxBytes rest[i]! := by
      intro i hi
      have next := step (i + 1) (by simpa using hi)
      simpa [Nat.add_assoc, Nat.add_comm, Nat.add_left_comm] using next
    have tail := reachable rest (events + 1) (used + size + 1) maxEvents maxBytes h.2 h.1 tail_step
    simpa [Nat.add_assoc, Nat.add_comm, Nat.add_left_comm] using tail

#print axioms admits_iff
#print axioms admitted_u64_additions
#print axioms reachable

end Smithers.CatalogBudget
