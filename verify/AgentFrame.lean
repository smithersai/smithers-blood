import Std

namespace Smithers.AgentFrame

inductive Decision where
  | continue | complete (output : String) | park (reason message : String)
  deriving DecidableEq

/-- The typed receipt from accepted_transition becomes the first decision.
    The state remains fixed for later calls in this guest invocation. -/
def accept (previous proposed : Option Decision) : Option Decision :=
  previous.or proposed

theorem a_second_proposal_cannot_replace_the_first (first : Decision) (later : Option Decision) :
    accept (some first) later = some first := rfl

theorem a_refused_proposal_leaves_the_frame_open :
    accept none (none : Option Decision) = none := rfl

theorem the_first_valid_proposal_records_its_exact_value (first : Decision) :
    accept none (some first) = some first := rfl

/-- frame_tool_reply checks Closed before invoking the host service. -/
def mayInvoke (granted : Bool) (current : Option Decision) : Prop :=
  granted = true ∧ current = none

theorem a_closed_frame_cannot_dispatch_even_a_granted_tool (decision : Decision) :
    ¬ mayInvoke true (some decision) := by simp [mayInvoke]

theorem an_ungranted_tool_cannot_dispatch_in_an_open_frame : ¬ mayInvoke false none := by
  simp [mayInvoke]

/-- verify_frame_reply compares the entire closed response, including ordinal,
    so a prior successful result cannot cross into the closed phase. -/
def admitsReplay (closed : Bool) (fixed recorded : String) : Prop :=
  closed = false ∨ recorded = fixed

theorem a_closed_frame_replay_requires_the_exact_refusal (fixed recorded : String)
    (accepted : admitsReplay true fixed recorded) : recorded = fixed := by
  simpa [admitsReplay] using accepted

/-- execute_guest exposes its transition only after normal program completion
    under the explicit agent frame profile and durable tool journal. -/
def publish (profile finished : Bool) (chosen : Option Decision) : Option Decision :=
  if profile && finished then some (chosen.getD .continue) else none

theorem a_failed_guest_has_no_published_transition (profile : Bool) (chosen : Option Decision) :
    publish profile false chosen = none := by simp [publish]

theorem an_ordinary_code_mode_link_has_no_agent_transition (finished : Bool) (chosen : Option Decision) :
    publish false finished chosen = none := rfl

theorem a_finished_frame_preserves_its_validated_decision (decision : Decision) :
    publish true true (some decision) = some decision := rfl

theorem a_successful_frame_without_a_proposal_can_continue :
    publish true true none = some .continue := rfl

end Smithers.AgentFrame
