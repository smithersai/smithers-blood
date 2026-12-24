import Std

namespace Smithers.JournalAppend

def sentinel : Nat := 9007199254740991

/-- Model of `next_sequence`; the absent tail represents an empty index. -/
def allocate (tail : Option Nat) : Option Nat :=
  match tail with
  | none => some 0
  | some used => if used < sentinel - 1 then some (used + 1) else none

theorem starts_at_zero : allocate none = some 0 := rfl

theorem allocate_past_live_and_retired (live retired seq : Nat)
    (accepted : allocate (some (max live retired)) = some seq) :
    live < seq ∧ retired < seq ∧ seq < sentinel := by
  simp only [allocate] at accepted
  split at accepted
  · rename_i available
    have liveBound := Nat.le_max_left live retired
    have retiredBound := Nat.le_max_right live retired
    have seqEq := Option.some.inj accepted
    unfold sentinel at *
    omega
  · contradiction

theorem exhausted_iff (used : Nat) :
    allocate (some used) = none ↔ sentinel - 1 ≤ used := by
  simp [allocate]

inductive Receipt where
  | fenceLost
  | duplicate
  | conflict
  | accepted
  | failed
  deriving DecidableEq

/--
Decision order of `write_durable` and `append_in`. An earlier live row or
tombstone represents the same logical identity. An SQLite statement error or
commit failure leaves the old logical state by SQLite transaction atomicity.
The input booleans summarize the injected lease, dedup and commit observations.
-/
def publish (fence identityOnly commit : Bool) (old : Option String) (body : String) :
    Receipt × Option String :=
  if fence then
    match old with
    | some stored =>
      if identityOnly || stored == body then (.duplicate, old) else (.conflict, old)
    | none =>
      if commit then (.accepted, some body) else (.failed, none)
  else
    (.fenceLost, old)

theorem no_receipt_exposed_after_fence_loss (policy commit : Bool) (old : Option String) (body : String) :
    publish false policy commit old body = (.fenceLost, old) := rfl

theorem committed_append_replays_unchanged (policy : Bool) (body : String) :
    publish true policy true none body = (.accepted, some body) ∧
    publish true policy true (some body) body = (.duplicate, some body) := by
  simp [publish]

theorem content_policy_refuses_different_bytes (stored body : String) (different : stored ≠ body) :
    publish true false true (some stored) body = (.conflict, some stored) := by
  simp [publish, different]

theorem identity_policy_preserves_original_bytes (stored body : String) :
    publish true true true (some stored) body = (.duplicate, some stored) := rfl

theorem failed_write_leaves_identity_free (policy : Bool) (body : String) :
    publish true policy false none body = (.failed, none) := rfl

end Smithers.JournalAppend
