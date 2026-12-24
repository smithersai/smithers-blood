import Std
import Init.Omega

namespace Smithers.ModelFraming

inductive Format where
  | ndjson | sse

structure Budget where
  record : Nat := 0
  linePresent : Bool := false
  afterCr : Bool := false

/-- The record state in charge_chunk. The raw response charge is independent
    and includes both bytes of CRLF. -/
def byteBudget (format : Format) (before : Budget) (byte : Nat) : Budget :=
  if byte = 10 ∧ before.afterCr = true then { before with afterCr := false }
  else if byte = 10 ∨ byte = 13 then
    { record := match format with
        | .sse => if before.linePresent then before.record + 1 else 0
        | .ndjson => 0
      afterCr := decide (byte = 13) }
  else
    { record := before.record + 1, linePresent := true, afterCr := false }

theorem the_lf_after_a_cr_does_not_charge_the_record (format : Format) (before : Budget)
    (cr : before.afterCr = true) :
    byteBudget format before 10 = { before with afterCr := false } := by
  simp [byteBudget, cr]

theorem an_sse_line_terminator_charges_one_normalized_byte (before : Budget)
    (content : before.linePresent = true) :
    (byteBudget .sse before 13).record = before.record + 1 := by simp [byteBudget, content]

theorem an_sse_blank_line_starts_a_new_record (before : Budget)
    (empty : before.linePresent = false) : (byteBudget .sse before 13).record = 0 := by
  simp [byteBudget, empty]

theorem an_ndjson_line_does_not_count_its_delimiter (before : Budget) :
    (byteBudget .ndjson before 13).record = 0 := by simp [byteBudget]

def charge (format : Format) (limit : Nat) : Budget → List Nat → Option Budget
  | before, [] => some before
  | before, byte :: tail =>
    let next := byteBudget format before byte
    if next.record ≤ limit then charge format limit next tail else none

theorem validated_bytes_have_the_same_record_state_across_partitions
    (format : Format) (limit : Nat) (first second : List Nat) (before : Budget) :
    charge format limit before (first ++ second) =
      (charge format limit before first).bind (fun after => charge format limit after second) := by
  induction first generalizing before with
  | nil => rfl
  | cons byte tail ih =>
      simp only [List.cons_append, charge]
      split
      · exact ih _
      · rfl

theorem the_safe_subtraction_check_is_the_raw_response_bound (seen length limit : Nat)
    (prior : seen ≤ limit) : length ≤ limit - seen ↔ seen + length ≤ limit := by omega

/-- FrameDecoder.feed calls emit_line only after charge_chunk succeeds. -/
def framesOfChunk (allowed : Bool) (frames : List String) : List String :=
  if allowed then frames else []

theorem a_refused_chunk_cannot_emit_its_valid_prefix (frames : List String) :
    framesOfChunk false frames = [] := rfl

def beforeDone (frames : List String) : List String := frames.takeWhile (fun value => decide (value ≠ "[DONE]"))

theorem a_completion_sentinel_disposes_of_the_remaining_frames (tail : List String) :
    beforeDone ("[DONE]" :: tail) = [] := rfl

theorem another_frame_is_emitted_before_the_rest (head : String) (tail : List String)
    (different : head ≠ "[DONE]") : beforeDone (head :: tail) = head :: beforeDone tail := by
  simp [beforeDone, List.takeWhile, different]

end Smithers.ModelFraming
