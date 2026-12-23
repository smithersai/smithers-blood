import Std

namespace Smithers.RunCancel

inductive Status where
  | pending | suspended | running | completed | failed | cancelled
  deriving DecidableEq

def terminal : Status → Bool
  | .completed | .failed | .cancelled => true
  | _ => false

structure Row where
  status : Status
  requestedAt : Option Nat
  deriving DecidableEq

/-- The two predicates in `write_cancel`. The writer lock serializes callers. -/
def update (row : Row) (now : Nat) : Row :=
  if !terminal row.status && row.requestedAt.isNone then { row with requestedAt := some now } else row

theorem terminal_is_unchanged (settled : terminal row.status = true) (now : Nat) :
    update row now = row := by
  simp [update, settled]

theorem request_is_immutable (previous : row.requestedAt = some first) (now : Nat) :
    update row now = row := by
  simp [update, previous]

theorem status_is_unchanged (row : Row) (now : Nat) : (update row now).status = row.status := by
  unfold update
  split <;> rfl

theorem at_most_one_request (row : Row) (first second : Nat) :
    update (update row first) second = update row first := by
  by_cases done : terminal row.status = true
  · simp [update, done]
  · cases h : row.requestedAt <;> simp [update, done, h]

inductive Miss where
  | notFound | terminal (status : Status) | alreadyRequested (atMs : Nat)
  deriving DecidableEq

def mergeMiss : Miss → Miss → Miss
  | .alreadyRequested n, .terminal _ => .alreadyRequested n
  | .alreadyRequested n, .notFound => .alreadyRequested n
  | _, current => current

theorem latest_live_request_wins (previous : Miss) (now : Nat) :
    mergeMiss previous (.alreadyRequested now) = .alreadyRequested now := by
  cases previous <;> rfl

theorem terminal_cannot_hide_request (atMs : Nat) (history : List Status) :
    history.foldl (fun last status => mergeMiss last (.terminal status)) (.alreadyRequested atMs) =
      .alreadyRequested atMs := by
  induction history with
  | nil => rfl
  | cons _ _ step => exact step

/-- One bit for each distinct target row in the SQLite receipt. -/
def publishedCount : List Bool → Nat
  | [] => 0
  | good :: tail => good.toNat + publishedCount tail

theorem published_count_is_bounded (rows : List Bool) : publishedCount rows ≤ rows.length := by
  induction rows with
  | nil => decide
  | cons good tail bounded => cases good <;> simp [publishedCount] <;> omega

theorem full_publication_checks_every_target (rows : List Bool) (full : publishedCount rows = rows.length) :
    ∀ bit ∈ rows, bit = true := by
  induction rows with
  | nil => simp
  | cons good tail step =>
    have bounded := published_count_is_bounded tail
    cases good with
    | false => simp [publishedCount] at full; omega
    | true =>
      simp [publishedCount] at full
      simp only [List.mem_cons, forall_eq_or_imp]
      exact ⟨True.intro, step (by omega)⟩

#print axioms terminal_is_unchanged
#print axioms request_is_immutable
#print axioms status_is_unchanged
#print axioms at_most_one_request
#print axioms latest_live_request_wins
#print axioms terminal_cannot_hide_request
#print axioms published_count_is_bounded
#print axioms full_publication_checks_every_target

end Smithers.RunCancel
