import Std
import Init.Omega

namespace Smithers.WorkflowInputBindings

/-- locate_bindings measures the canonical input as a sequence of static
    fragments and null leaves. Static fragments include framing, keys,
    separators, or a whole subtree with no bound leaf. -/
inductive Piece where
  | literal : List UInt8 → Piece
  | boundNull : Nat → Piece

def nullBytes : List UInt8 := [110, 117, 108, 108]

def original : List Piece → List UInt8
  | [] => []
  | .literal bytes :: tail => bytes ++ original tail
  | .boundNull _ :: tail => nullBytes ++ original tail

def offsets (cursor : Nat) : List Piece → List Nat
  | [] => []
  | .literal bytes :: tail => offsets (cursor + bytes.length) tail
  | .boundNull _ :: tail => cursor :: offsets (cursor + 4) tail

theorem an_offset_never_precedes_the_initial_cursor (pieces : List Piece) (cursor offset : Nat)
    (recorded : offset ∈ offsets cursor pieces) : cursor ≤ offset := by
  induction pieces generalizing cursor with
  | nil => simp [offsets] at recorded
  | cons piece tail ih =>
    cases piece with
    | literal bytes =>
      have later := ih (cursor + bytes.length) (by simpa [offsets] using recorded)
      omega
    | boundNull id =>
      simp only [offsets, List.mem_cons] at recorded
      rcases recorded with same | later
      · omega
      · have bound := ih (cursor + 4) later
        omega

theorem replacing_one_leaf_cannot_consume_the_next_leaf (tail : List Piece) (cursor offset id : Nat)
    (later : offset ∈ (offsets cursor (.boundNull id :: tail)).tail) :
    cursor + 4 ≤ offset := by
  exact an_offset_never_precedes_the_initial_cursor tail (cursor + 4) offset later

theorem a_bound_leaf_advances_across_exactly_four_input_bytes (id : Nat) (tail : List Piece) :
    (original (.boundNull id :: tail)).drop 4 = original tail := by
  simp [original, nullBytes]

theorem a_literal_null_string_is_never_a_binding (bytes : List UInt8) (cursor : Nat) :
    offsets cursor [.literal bytes] = [] := rfl

/-- append_binding emits static bytes and then one replacement from a settled
    source. Offsets advance over the original null and never inspect the newly
    emitted bytes, even if the replacement contains another JSON null. -/
def materialize (settled : Nat → Option (List UInt8)) : List Piece → Option (List UInt8)
  | [] => some []
  | .literal bytes :: tail => (materialize settled tail).map (bytes ++ ·)
  | .boundNull source :: tail => do
    let value ← settled source
    let rest ← materialize settled tail
    pure (value ++ rest)

theorem missing_reference_prevents_the_whole_input (settled : Nat → Option (List UInt8))
    (source : Nat) (tail : List Piece) (missing : settled source = none) :
    materialize settled (.boundNull source :: tail) = none := by
  simp [materialize, missing]

theorem literal_prefix_preserves_a_missing_reference (settled : Nat → Option (List UInt8))
    (bytes : List UInt8) (tail : List Piece) (missing : materialize settled tail = none) :
    materialize settled (.literal bytes :: tail) = none := by
  simp [materialize, missing]

theorem present_null_is_inserted_as_a_json_value (tail : List Piece) (source : Nat) :
    materialize (fun _ => some nullBytes) (.boundNull source :: tail) =
    (materialize (fun _ => some nullBytes) tail).map (nullBytes ++ ·) := by
  cases h : materialize (fun _ => some nullBytes) tail <;> simp [materialize, h]

theorem no_reference_leaves_canonical_input_unchanged (input : List UInt8)
    (settled : Nat → Option (List UInt8)) :
    materialize settled [.literal input] = some input := by
  simp [materialize]

/-- A subtemplate can be resolved separately, even when both sides use
    the same source or a replacement itself contains the bytes of null. -/
theorem materialize_append (settled : Nat → Option (List UInt8)) (left right : List Piece) :
    materialize settled (left ++ right) =
      (materialize settled left).bind (fun xs =>
        (materialize settled right).map (fun ys => xs ++ ys)) := by
  induction left with
  | nil => simp [materialize]
  | cons piece rest ih =>
    cases piece with
    | literal bytes =>
      simp only [List.cons_append, materialize, ih]
      cases materialize settled rest <;> cases materialize settled right <;> simp [List.append_assoc]
    | boundNull source =>
      simp only [List.cons_append, materialize, ih]
      cases settled source <;> cases materialize settled rest <;>
        cases materialize settled right <;> simp [List.append_assoc]

theorem missing_reference_anywhere_prevents_materialization
    (settled : Nat → Option (List UInt8)) (before after : List Piece)
    (source : Nat) (missing : settled source = none) :
    materialize settled (before ++ .boundNull source :: after) = none := by
  rw [materialize_append, missing_reference_prevents_the_whole_input settled source after missing]
  cases materialize settled before <;> rfl

/-- For child calls, only the payload contains bound leaves. The surrounding
    bytes include the serialized definition and the envelope delimiters. -/
theorem child_envelope_bytes_are_preserved
    (settled : Nat → Option (List UInt8)) (opening closing : List UInt8)
    (payload : List Piece) (resolved : List UInt8)
    (ready : materialize settled payload = some resolved) :
    materialize settled (.literal opening :: (payload ++ [.literal closing])) =
      some (opening ++ resolved ++ closing) := by
  simp [materialize, materialize_append, ready, List.append_assoc]

/-- append_input_fragment compares the fragment's size to what remains
    before appending either static bytes or the resolved value. -/
def admits (budget used size : Nat) : Prop := size ≤ budget - used

theorem a_successful_append_preserves_the_output_limit (budget used size : Nat)
    (within : used ≤ budget) (accepted : admits budget used size) :
    used + size ≤ budget := by
  unfold admits at accepted
  omega

theorem a_positive_fragment_is_refused_at_the_limit (limit size : Nat) (positive : 0 < size) :
    ¬ admits limit limit size := by
  unfold admits
  omega

end Smithers.WorkflowInputBindings
