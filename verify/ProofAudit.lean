import Lean

open Lean Elab Command

elab "#audit_local_proofs" : command => do
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  let env ← getEnv
  let mut theorems : Nat := 0
  for (name, declaration) in env.constants.toList do
    if (env.getModuleIdxFor? name).isSome then continue
    if let .thmInfo _ := declaration then
      theorems := theorems + 1
    let axioms ← collectAxioms name
    let forbidden := axioms.filter (!allowed.contains ·)
    unless forbidden.isEmpty do
      throwError "forbidden proof axioms in {name}: {forbidden.toList}"
  if theorems == 0 then
    throwError "proof audit found no local theorems"
  logInfo m!"Audited {theorems} local theorems"
