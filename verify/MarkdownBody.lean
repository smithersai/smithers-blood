import Std

namespace Smithers.MarkdownBody

/-- `MarkdownBodies.Filesystem.load` derives a body only from a measured
    source whose digest and resource directory match the reference. Digests
    are observations from the injected SHA-256 service. -/
def verified (expected : Option Nat) (observed expectedDirectory actualDirectory : Nat) : Bool :=
  decide (expected = some observed) && decide (expectedDirectory = actualDirectory)

theorem an_unmeasured_body_never_loads (observed expectedDirectory actualDirectory : Nat) :
    verified none observed expectedDirectory actualDirectory = false := by simp [verified]

theorem changed_content_is_refused (expected observed expectedDirectory actualDirectory : Nat)
    (changed : expected ≠ observed) :
    verified (some expected) observed expectedDirectory actualDirectory = false := by simp [verified, changed]

theorem body_reference_cannot_redirect_resource_directory (expected : Option Nat) (observed left right : Nat)
    (changed : left ≠ right) : verified expected observed left right = false := by simp [verified, changed]

theorem identical_source_and_directory_admit_body (observed directory : Nat) :
    verified (some observed) observed directory directory = true := by simp [verified]

/-- `markdown_body` receives the character sequence immediately after a
    syntactically valid closing fence. Only one conventional line ending
    is removed there. -/
def afterFence : List Char → List Char
  | '\r' :: '\n' :: tail => tail
  | '\n' :: tail => tail
  | content => content

theorem closing_crlf_is_consumed_exactly_once (body : List Char) :
    afterFence ('\r' :: '\n' :: body) = body := rfl

theorem closing_lf_is_consumed_exactly_once (body : List Char) :
    afterFence ('\n' :: body) = body := rfl

theorem unicode_line_separator_remains_in_the_body (body : List Char) :
    afterFence (Char.ofNat 0x2028 :: body) = Char.ofNat 0x2028 :: body := rfl

/-- `render_prompt` appends decoded arguments after the skill resources
    section, and keeps an empty argument from producing another section. -/
def render (base args : String) : String := if args = "" then base else base ++ "\n\n" ++ args

theorem empty_arguments_add_no_text (base : String) : render base "" = base := by simp [render]

theorem supplied_arguments_keep_their_whitespace (base args : String) (nonempty : args ≠ "") :
    render base args = base ++ "\n\n" ++ args := by simp [render, nonempty]

end Smithers.MarkdownBody
