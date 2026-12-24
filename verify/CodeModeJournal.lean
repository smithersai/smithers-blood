import Std

namespace Smithers.CodeModeJournal

inductive Route where
  | replay
  | append
  | diverged
  deriving DecidableEq

/-- The native route_call gives every in-range prior ordinal to replay, with
    precisely one live slot immediately beyond an unfinished prefix. -/
def route (count ordinal : Nat) (completed : Bool) : Route :=
  if ordinal < count then .replay
  else if ordinal = count ∧ completed = false then .append
  else .diverged

theorem prior_reads_use_replay (count ordinal : Nat) (completed : Bool) (prior : ordinal < count) :
    route count ordinal completed = .replay := by
  simp [route, prior]

theorem first_unrecorded_call_can_append (count : Nat) : route count count false = .append := by
  simp [route]

theorem completed_link_cannot_append (count ordinal : Nat) :
    route count ordinal true ≠ .append := by
  by_cases prior : ordinal < count <;> simp [route, prior]

theorem a_gap_cannot_append (count ordinal : Nat) (completed : Bool) (gap : count < ordinal) :
    route count ordinal completed = .diverged := by
  have greater : ¬ordinal < count := Nat.not_lt.mpr (Nat.le_of_lt gap)
  have unequal : ordinal ≠ count := Nat.ne_of_gt gap
  simp [route, greater, unequal]

structure Receipt where
  identity : String
  reply : String

def readReply (stored : Receipt) (identity : String) : Option String :=
  if stored.identity = identity then some stored.reply else none

theorem changed_request_cannot_read_reply (stored : Receipt) (identity : String) (changed : stored.identity ≠ identity) :
    readReply stored identity = none := by
  simp [readReply, changed]

theorem replay_returns_the_committed_reply (stored : Receipt) :
    readReply stored stored.identity = some stored.reply := by
  simp [readReply]

/-- settle_call checks the prefix under the writer lock and only extends it by
    a newly committed reply. A winner at this ordinal is consulted via readReply. -/
def settle (rows : List Receipt) (candidate : Receipt) (ordinal : Nat) (closed committed : Bool) : List Receipt :=
  if route rows.length ordinal closed = .append ∧ committed = true then rows ++ [candidate] else rows

theorem failed_write_preserves_prefix (rows : List Receipt) (candidate : Receipt) (ordinal : Nat) (closed : Bool) :
    settle rows candidate ordinal closed false = rows := by
  simp [settle]

theorem new_commit_adds_one_slot (rows : List Receipt) (candidate : Receipt) :
    (settle rows candidate rows.length false true).length = rows.length + 1 := by
  simp [settle, first_unrecorded_call_can_append]

theorem a_racing_settlement_cannot_overwrite (rows : List Receipt) (first second : Receipt) :
    let committed := settle rows first rows.length false true
    settle committed second rows.length false true = committed := by
  dsimp
  simp [settle, route]

/-- finish_link refuses a short or longer execution under the same link identity. -/
def finish (priorCount observedCount : Nat) (committed : Bool) : Bool :=
  decide (priorCount = observedCount) && committed

theorem shorter_execution_cannot_complete (prior observed : Nat) (isShort : observed < prior) (committed : Bool) :
    finish prior observed committed = false := by
  simp [finish, Nat.ne_of_gt isShort]

theorem longer_execution_cannot_complete (prior observed : Nat) (isLong : prior < observed) (committed : Bool) :
    finish prior observed committed = false := by
  simp [finish, Nat.ne_of_lt isLong]

theorem exact_prefix_completes_after_commit (count : Nat) :
    finish count count true = true := by
  simp [finish]

end Smithers.CodeModeJournal
