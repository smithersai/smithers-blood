import Lean

open Lean Elab Command

elab "#audit_proof_module " moduleName:ident count:num : command => do
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  let env ← getEnv
  let mut theorems : Nat := 0
  let some index := env.getModuleIdx? moduleName.getId
    | throwError "proof audit could not find module {moduleName.getId}"
  for name in env.header.moduleData[index.toNat]!.constNames do
    let some declaration := env.find? name
      | throwError "proof audit could not find {name} from {moduleName.getId}"
    if let .thmInfo _ := declaration then
      theorems := theorems + 1
    let axioms ← collectAxioms name
    let forbidden := axioms.filter (!allowed.contains ·)
    unless forbidden.isEmpty do
      throwError "forbidden proof axioms in {name}: {forbidden.toList}"
  if theorems == 0 || theorems != count.getNat then
    throwError "proof audit expected {count.getNat} theorems in {moduleName.getId}, found {theorems}"
  logInfo m!"Audited {theorems} theorems in {moduleName.getId}"
