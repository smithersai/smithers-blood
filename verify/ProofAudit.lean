import Lean

open Lean Elab Command

elab "#audit_proof_module " moduleName:ident count:num : command => do
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  let env ← getEnv
  let mut theorems : Nat := 0
  for (name, declaration) in env.constants.toList do
    let some index := env.getModuleIdxFor? name | continue
    if env.header.moduleNames[index.toNat]? != some moduleName.getId then continue
    if let .thmInfo _ := declaration then
      theorems := theorems + 1
    let axioms ← collectAxioms name
    let forbidden := axioms.filter (!allowed.contains ·)
    unless forbidden.isEmpty do
      throwError "forbidden proof axioms in {name}: {forbidden.toList}"
  if theorems == 0 || theorems != count.getNat then
    throwError "proof audit expected {count.getNat} theorems in {moduleName.getId}, found {theorems}"
  logInfo m!"Audited {theorems} theorems in {moduleName.getId}"
