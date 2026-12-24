import Std

namespace Smithers.CodeModeSystem

/-- The leading 53 bits of the seven bytes requested in unit_random. -/
def bucket (bits : Nat) : Nat := bits / 8 % 2 ^ 53

theorem bucket_is_strictly_below_one (bits : Nat) : bucket bits < 2 ^ 53 := by
  exact Nat.mod_lt _ (by decide)

theorem each_bucket_has_eight_representatives (n tail : Nat) (nRange : n < 2 ^ 53)
    (tailRange : tail < 8) : bucket (8 * n + tail) = n := by
  have quotient : (8 * n + tail) / 8 = n := by omega
  simp [bucket, quotient, Nat.mod_eq_of_lt nRange]

/-- Mathematical epoch conversion used by epoch_millis, whose signed division
    branch corrects truncation when a negative remainder is present. -/
def epochMillis (ns : Int) : Int := ns / 1000000

theorem epoch_millis_is_lower_boundary (ns : Int) : epochMillis ns * 1000000 ≤ ns := by
  unfold epochMillis
  omega

theorem next_epoch_millisecond_is_exclusive (ns : Int) : ns < (epochMillis ns + 1) * 1000000 := by
  unfold epochMillis
  omega

/-- The CLI requires an explicit replay address and ledger in system mode. -/
def launchAllowed (systemTools hasLedger : Bool) : Bool := !systemTools || hasLedger

theorem system_tools_require_ledger : launchAllowed true false = false := rfl

theorem ordinary_code_mode_can_run_without_ledger : launchAllowed false false = true := rfl

/-- The first committed tool observation wins even if concurrent workers
    independently sample different clock or entropy values. -/
def reply (persisted : Option Nat) (fresh : Nat) : Nat := persisted.getD fresh

theorem retry_reuses_the_committed_observation (winner fresh : Nat) :
    reply (some winner) fresh = winner := rfl

theorem different_racing_observations_return_the_same_winner (winner first second : Nat) :
    reply (some winner) first = reply (some winner) second := rfl

end Smithers.CodeModeSystem
