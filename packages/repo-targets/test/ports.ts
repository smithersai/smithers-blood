// Test-only constructor records. No target runner, package loader, or provider.
import {posix} from "node:path"
import {registerHooks} from "node:module"
if (process.env.REPO_TARGETS_ORACLE !== process.cwd() || import.meta.dirname !== process.cwd()) {
  throw Error("Run test/reference.sh in its isolated fixture")
}
export const findCompiler = () => { throw Error("inject the synthetic project") }
export const formatDiagnostic = String
export const projectImports = ({compiler}: any) => compiler
export const parseESTree = () => { throw Error("no VibeLang parser in this fixture") }
export const file = (path:string) => ({_tag:"File",path})
export const glob = (pattern:string, opts={}) => ({_tag:"Glob",pattern,exclude:[],...opts})
export const Glob = {make:(opts:any)=>({_tag:"Glob",...opts})}
export const gitDiff = (opts: any) => ({_tag:"GitDiff",...opts})
export const resolvePath = (cwd:string,x:string) =>
  posix.normalize(x.startsWith("//") ? x.slice(2) : posix.join(cwd,x)).replace(/^\.\//,"")
export const entrypoint = (entry:any,args:string[]=[]) => ({name:"entrypoint",entry,args})
export const Input = {Glob,resolvePath}
const target = (rule:string) => (attrs:any) => ({
  rule,attrs,dependencies:[] as unknown[],
  provide(...deps:unknown[]) {return {...this,dependencies:deps}},
})
export const BunSuite=target("BunSuite"), DocsParity=target("DocsParity"), Dprint=target("Dprint")
export const EsLint=target("EsLint"), Filegroup=target("Filegroup"), NodeBench=target("NodeBench")
export const NodeTest=target("NodeTest"), TsBuild=target("TsBuild"), Typecheck=target("Typecheck")
export const Vitest=target("Vitest"), VitestBench=target("VitestBench"), Suite=target("Suite")
export const LlmLint=target("LlmLint"), JevLint=target("JevLint")
export const Smithers={NodeTest, entrypoint, file, glob, Input, JevLint}

registerHooks({ resolve(specifier,context,next) {
  const mocked = specifier === "@smthrs/targets" || specifier.startsWith("@smthrs/targets/") ||
    specifier === "vibelang/project" || specifier === "vibelang/eslint"
  return mocked ? {url:import.meta.url,shortCircuit:true} : next(specifier,context)
}})
