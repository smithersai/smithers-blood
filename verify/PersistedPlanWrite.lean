import Std

namespace Smithers.PersistedPlanWrite

structure Envelope where
  id : String
  flow : String
  base : String
  digest : String
  generation : Nat
  createdAt : Nat
  deriving DecidableEq

/-- The guard shared by prefix_matches and the SQL match in advance_plan. -/
def matchesPrefix (current requested : Envelope) (priorDigest : String) : Prop :=
  current.id = requested.id ∧ current.flow = requested.flow ∧
  current.base = requested.base ∧ current.digest = priorDigest ∧ current.generation + 1 = requested.generation

def advance (current requested : Envelope) : Envelope :=
  { current with generation := requested.generation, digest := requested.digest }

theorem advancement_preserves_the_approved_base_and_creation_time (current requested : Envelope) :
    (advance current requested).base = current.base ∧
    (advance current requested).createdAt = current.createdAt := ⟨rfl, rfl⟩

theorem stale_same_generation_contender_cannot_advance (current first contender : Envelope)
    (sameGeneration : first.generation = contender.generation) (priorDigest : String) :
    ¬ matchesPrefix (advance current first) contender priorDigest := by
  intro later
  have impossible : first.generation + 1 = contender.generation := later.2.2.2.2
  rw [← sameGeneration] at impossible
  omega

inductive RecordVerdict where
  | existingSame | conflict (digest : String)
  deriving DecidableEq

/-- record_plan compares a fully verified generation-zero identity when a
    separate writer already reserved that plan ID. -/
def existingVerdict (current requested : Envelope) : RecordVerdict :=
  if current.base = requested.base then .existingSame else .conflict current.digest

theorem rerecording_an_approved_base_converges_after_append (current requested next : Envelope)
    (sameBase : current.base = requested.base) :
    existingVerdict (advance current next) requested = .existingSame := by
  simp [existingVerdict, advance, sameBase]

theorem conflict_reports_the_current_digest (current requested : Envelope) (changed : current.base ≠ requested.base) :
    existingVerdict current requested = .conflict current.digest := by
  simp [existingVerdict, changed]

structure PlanState where
  envelope : Envelope
  nodes : List String
  edges : List (String × String)
  deriving DecidableEq

/-- The result of append_plan's serialized write. SQLite commits the envelope,
    nodes and edges together, or discards all of them on transaction failure. -/
def publish (prior : PlanState) (requested : Envelope) (newNodes : List String)
    (newEdges : List (String × String)) (committed : Bool) : PlanState :=
  if committed then ⟨advance prior.envelope requested, prior.nodes ++ newNodes, prior.edges ++ newEdges⟩
  else prior

theorem rejected_append_leaves_the_envelope_nodes_and_edges (prior : PlanState) (requested : Envelope)
    (newNodes : List String) (newEdges : List (String × String)) :
    publish prior requested newNodes newEdges false = prior := rfl

theorem committed_append_preserves_all_prefix_rows (prior : PlanState) (requested : Envelope)
    (newNodes : List String) (newEdges : List (String × String)) :
    (publish prior requested newNodes newEdges true).nodes = prior.nodes ++ newNodes ∧
    (publish prior requested newNodes newEdges true).edges = prior.edges ++ newEdges := ⟨rfl, rfl⟩

end Smithers.PersistedPlanWrite
