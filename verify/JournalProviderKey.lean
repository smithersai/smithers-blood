import Std

namespace Smithers.JournalProviderKey

/-- Within `provider_key_text`, a token starts at a word boundary, starts
with one of the provider prefixes, and has an alphanumeric initial suffix
character followed by at least seven token characters. ASCII case is
already folded by the caller. -/
def recognized (previousAlnum hasPrefix firstSuffixAlnum : Bool) (suffixLength : Nat) : Bool :=
  !previousAlnum && hasPrefix && firstSuffixAlnum && decide (8 ≤ suffixLength)

theorem a_fragment_inside_an_ordinary_word_is_preserved
    (hasPrefix firstSuffixAlnum : Bool) (suffixLength : Nat) :
    recognized true hasPrefix firstSuffixAlnum suffixLength = false := rfl

theorem a_short_fragment_is_preserved (boundary hasPrefix firstSuffixAlnum : Bool)
    (length : Nat) (short : length < 8) :
    recognized boundary hasPrefix firstSuffixAlnum length = false := by
  simp [recognized, Nat.not_le.mpr short]

theorem a_provider_key_at_a_boundary_is_masked (length : Nat) (enough : 8 ≤ length) :
    recognized false true true length = true := by
  simp [recognized, enough]

end Smithers.JournalProviderKey
