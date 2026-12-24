import Std
import Init.Omega

namespace Smithers.ArtifactStore

/-- The index and the extra end-of-file byte used by read_sized are bounded
    by bounded_blob_size. The limit below is the filesystem adapter's limit. -/
def admitted (size : Int) (limit : Nat) : Prop :=
  0 ≤ size ∧ size ≤ Int.ofNat limit

theorem a_negative_file_size_cannot_allocate (size : Int) (limit : Nat) (negative : size < 0) :
    ¬ admitted size limit := by
  intro accepted
  exact (Int.not_lt.mpr accepted.1) negative

theorem the_end_of_file_probe_fits_the_blob_budget (size : Int) (limit : Nat)
    (accepted : admitted size limit) : size.toNat + 1 ≤ limit + 1 := by
  have fits := Int.toNat_le_toNat accepted.2
  change size.toNat ≤ limit at fits
  exact Nat.succ_le_succ fits

def readable (expected measured : String) (present : Bool) : Prop :=
  present = true ∧ measured = expected

theorem a_corrupt_file_cannot_be_returned (expected measured : String)
    (different : measured ≠ expected) : ¬ readable expected measured true := by
  simp [readable, different]

theorem a_disappeared_file_cannot_be_returned (expected measured : String) :
    ¬ readable expected measured false := by simp [readable]

structure FileId where
  device : Nat
  inode : Nat
  deriving DecidableEq

/-- Corresponds to the generation link and identity guards in replace_blob.
    The filesystem must supply atomic exclusive links and rename. A peer using
    Smithers FileLease must acquire the same token-named claim before it reaps. -/
def publish (existing : Option ByteArray) (staged : ByteArray) (owner : FileId)
    (lock claim : Option FileId) (synced renamed : Bool) : Option ByteArray :=
  if lock = some owner ∧ claim = some owner ∧ synced = true ∧ renamed = true then
    some staged
  else existing

theorem an_unsynced_scratch_cannot_replace_a_blob (existing : Option ByteArray) (staged : ByteArray)
    (owner : FileId) (lock claim : Option FileId) (renamed : Bool) :
    publish existing staged owner lock claim false renamed = existing := by
  simp [publish]

theorem a_held_foreign_lease_cannot_publish (existing : Option ByteArray) (staged : ByteArray)
    (owner foreign : FileId) (different : foreign ≠ owner) (claim : Option FileId) :
    publish existing staged owner (some foreign) claim true true = existing := by
  simp [publish, different]

theorem an_unclaimed_lease_cannot_publish (existing : Option ByteArray) (staged : ByteArray)
    (owner : FileId) : publish existing staged owner (some owner) none true true = existing := by
  simp [publish]

theorem a_successful_replace_publishes_the_complete_snapshot (existing : Option ByteArray) (staged : ByteArray)
    (owner : FileId) : publish existing staged owner (some owner) (some owner) true true = some staged := by
  simp [publish]

/-- remove_owned compares the live directory entry to the retained descriptor. -/
def removeOwned (entry : Option FileId) (owner : FileId) : Option FileId :=
  if entry = some owner then none else entry

theorem a_replaced_entry_is_preserved (owner other : FileId) (different : other ≠ owner) :
    removeOwned (some other) owner = some other := by simp [removeOwned, different]

end Smithers.ArtifactStore
