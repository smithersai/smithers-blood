import Std

namespace Smithers.HarnessDetection

structure Candidate where
  absolute : Bool
  installed : Bool
  path : Nat
  deriving DecidableEq

/-- `candidate_dirs` yields configured candidates before filtered PATH entries.
    The filesystem signals and absolute-path verdicts come from the host adapter
    and portable path policy, respectively. -/
def choose (candidates : List Candidate) : Option Candidate :=
  candidates.find? fun candidate => candidate.absolute && candidate.installed

theorem chosen_candidate_must_be_absolute (candidates : List Candidate) (chosen : Candidate)
    (h : choose candidates = some chosen) : chosen.absolute = true := by
  have accepted := List.find?_some h
  exact (Bool.and_eq_true_iff.mp accepted).1

theorem chosen_candidate_must_be_installed (candidates : List Candidate) (chosen : Candidate)
    (h : choose candidates = some chosen) : chosen.installed = true := by
  have accepted := List.find?_some h
  exact (Bool.and_eq_true_iff.mp accepted).2

theorem relative_candidate_is_ignored (candidate : Candidate) (rest : List Candidate)
    (relative : candidate.absolute = false) : choose (candidate :: rest) = choose rest := by simp [choose, relative]

theorem configured_candidate_wins_before_later_path (candidate : Candidate) (rest : List Candidate)
    (absolute : candidate.absolute = true) (installed : candidate.installed = true) :
    choose (candidate :: rest) = some candidate := by simp [choose, absolute, installed]

/-- `detect_harnesses` skips credential and version probes for absent binaries.
    A probe's allowlist contains only runtime settings, including filtered PATH. -/
def credentialRead (installed absoluteHome : Bool) : Bool := installed && absoluteHome

theorem missing_binaries_do_not_read_credentials (home : Bool) : credentialRead false home = false := rfl

theorem relative_home_never_reads_credential_files (installed : Bool) : credentialRead installed false = false := by
  simp [credentialRead]

def probeEnv (allow : List Nat) (source : List (Nat × String)) : List (Nat × String) :=
  source.filter fun entry => allow.contains entry.1

theorem version_environment_only_uses_allowed_keys (allowed : List Nat) (source : List (Nat × String))
    (key : Nat) (value : String) (h : (key, value) ∈ probeEnv allowed source) : key ∈ allowed := by
  simp [probeEnv] at h
  exact h.2

theorem excluded_key_stays_out_of_child_environment (allowed : List Nat) (source : List (Nat × String))
    (key : Nat) (value : String) (h : key ∉ allowed) : (key, value) ∉ probeEnv allowed source := by
  intro found
  exact h (version_environment_only_uses_allowed_keys allowed source key value found)

/-- `clip_display` measures UTF-16 width per scalar, keeping only entire
    code points. Code-point widths are one or two for decoded Unicode. -/
def clip (budget : Nat) : List Nat → List Nat
  | [] => []
  | units :: tail => if units ≤ budget then units :: clip (budget - units) tail else []

theorem clipped_display_text_respects_the_width (widths : List Nat) (budget : Nat) :
    (clip budget widths).sum ≤ budget := by
  induction widths generalizing budget with
  | nil => simp [clip]
  | cons units tail prior =>
    unfold clip
    split
    · rename_i fit
      have bounded := prior (budget - units)
      simp
      omega
    · simp

theorem clipping_never_emits_half_of_a_scalar (units budget : Nat) (tail : List Nat) (h : budget < units) :
    clip budget (units :: tail) = [] := by simp [clip, Nat.not_le_of_gt h]

/-- `step_probe` checks time and capacity before appending, with a
    monotone injected clock and a finite read from the native pipe. -/
def capture (limit deadline used chunk elapsed : Nat) : Option Nat :=
  if elapsed < deadline && chunk ≤ limit - used then some (used + chunk) else none

theorem probe_capture_preserves_capacity (limit deadline used chunk elapsed count : Nat)
    (before : used ≤ limit) (accepted : capture limit deadline used chunk elapsed = some count) :
    count ≤ limit := by
  simp only [capture, Bool.and_eq_true, decide_eq_true_eq] at accepted
  split at accepted
  · rename_i fit
    simp only [Option.some.injEq] at accepted
    omega
  · contradiction

theorem expired_probe_discards_read (limit deadline used chunk elapsed : Nat) (expired : deadline ≤ elapsed) :
    capture limit deadline used chunk elapsed = none := by simp [capture, Nat.not_lt.mpr expired]

/-- Only EOF and a successful exit publish accumulated bytes. Error exits,
    timeout and overflow drop the complete capture. -/
def publish (eof success : Bool) (data : String) : Option String :=
  if eof && success then some data else none

theorem exit_failure_discards_capture (eof : Bool) (data : String) :
    publish eof false data = none := by simp [publish]

theorem partial_capture_is_not_published (success : Bool) (data : String) :
    publish false success data = none := by simp [publish]

inductive ProviderKey
  | opencode | anthropic | openai | gemini | google | kimi | cerebras | openrouter | unrelated
  deriving DecidableEq

inductive ModelCatalog
  | all | kimi | cerebras | unavailable
  deriving DecidableEq

/-- `model_list_spec` selects the only provider keys the host can append to
    the base version environment before executing a model list probe. -/
def credentials : ModelCatalog → List ProviderKey
  | .all => [.opencode, .anthropic, .openai, .gemini, .google, .kimi, .cerebras, .openrouter]
  | .kimi => [.kimi]
  | .cerebras => [.cerebras]
  | .unavailable => []

theorem list_probe_never_adds_unrelated_credentials (catalog : ModelCatalog) :
    .unrelated ∉ credentials catalog := by cases catalog <;> decide

theorem scoped_kimi_only_adds_kimi_credentials (key : ProviderKey) (allowed : key ∈ credentials .kimi) :
    key = .kimi := by simpa [credentials] using allowed

theorem scoped_cerebras_only_adds_cerebras_credentials (key : ProviderKey) (allowed : key ∈ credentials .cerebras) :
    key = .cerebras := by simpa [credentials] using allowed

/-- `parse_model_listing` computes the syntax, provider, and secret-match
    verdicts on each sanitized line. The result is capped after deduplication. -/
def admit (valid correctProvider echoesSecret : Bool) : Bool := valid && correctProvider && !echoesSecret

theorem published_model_is_valid_and_does_not_echo_an_injected_key (valid chosen echo : Bool)
    (accepted : admit valid chosen echo = true) : valid = true ∧ chosen = true ∧ echo = false := by
  simp [admit] at accepted
  exact ⟨accepted.1.1, accepted.1.2, accepted.2⟩

def catalog (uniqueModels : List String) : List String := uniqueModels.take 4096

theorem model_listing_bounds_published_ids (uniqueModels : List String) :
    (catalog uniqueModels).length ≤ 4096 := by
  simp only [catalog, List.length_take]
  exact Nat.min_le_left _ _

end Smithers.HarnessDetection
