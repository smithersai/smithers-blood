import Std
import Init.Omega

namespace Smithers.PersistedPlanCompile

inductive Visit where
  | unseen | entered | ordered
  deriving DecidableEq

inductive Traverse where
  | enter | rejectCycle | reuse
  deriving DecidableEq

/-- The mark check in draft_order. An entered vertex is on the active stack.
    Only an unseen vertex can push a frame for this generation. -/
def traverse : Visit → Traverse
  | .unseen => .enter
  | .entered => .rejectCycle
  | .ordered => .reuse

theorem a_back_edge_cannot_push_another_frame : traverse .entered = .rejectCycle := rfl

theorem a_known_ordered_vertex_is_never_pushed_again : traverse .ordered = .reuse := rfl

structure Work where
  waiting : Nat
  stacked : Nat
  edges : Nat
  deriving DecidableEq

/-- Each unseen vertex can require one push and one pop. Each stored outgoing
    edge consumes one cursor advance, even for a dependency already ordered. -/
def measure (state : Work) : Nat := 2 * state.waiting + state.stacked + state.edges

def enter (state : Work) : Work := { state with waiting := state.waiting - 1, stacked := state.stacked + 1 }
def emit (state : Work) : Work := { state with stacked := state.stacked - 1 }
def inspect (state : Work) : Work := { state with edges := state.edges - 1 }

theorem visiting_an_unseen_vertex_consumes_work (state : Work) (waiting : state.waiting > 0) :
    measure (enter state) < measure state := by
  simp [measure, enter]
  omega

theorem emitting_an_active_vertex_consumes_work (state : Work) (active : state.stacked > 0) :
    measure (emit state) < measure state := by
  simp [measure, emit]
  omega

theorem inspecting_one_remaining_edge_consumes_work (state : Work) (edge : state.edges > 0) :
    measure (inspect state) < measure state := by
  simp [measure, inspect]
  omega

/-- compile_nodes starts from the recorded nodes, then appends the vertices
    in draft_order with keys derived from already compiled references. -/
def combine (prior generation : List Nat) : List Nat := prior ++ generation

theorem elaboration_preserves_the_approved_prefix (prior generation : List Nat) :
    (combine prior generation).take prior.length = prior := by
  simp [combine]

end Smithers.PersistedPlanCompile
