// Capture only the pinned rubric text and constructor data. Runtime review
// selection, option validation, scope and dependencies are native Blood.
import "./ports.ts"
const T=await import("./packages/repo-targets/src/index.ts")
const j=(x:unknown)=>JSON.stringify(x)
const inputs=(rows:any[])=>"["+rows.map(v=>"glob("+j(v.pattern.slice(2))+")").join(", ")+"]"
const title=(v:string)=>v[0].toUpperCase()+v.slice(1)
console.log("namespace smithers.repo_targets;\n")
console.log("// Generated from the pinned review data by test/presets.ts.")
console.log("pub const smithers_review_prompt: str = "+j(T.smithersReviewPrompt)+"\n")
console.log("priv fn preset(kind: Review) -> Rubric {\n    match kind {")
for(const [kind,fn] of Object.entries({Docs:T.ReviewDocsAgainstCode,Jsdoc:T.ReviewJsdocAgainstCode,Durable:T.ReviewTagsMigrationsAndKeys})) {
  const r = (fn({cwd:"."}) as any).attrs
  console.log("        ."+kind+" => Rubric {")
  console.log("            summary: "+j(r.summary)+",")
  console.log("            include: "+inputs(r.include)+", context: "+inputs(r.context)+",")
  console.log("            batch_size: "+r.batchSize+", fail_on: ."+title(r.failOn)+",")
  console.log("            rubric: "+j(r.rubric)+",\n        },")
}
console.log("    }\n}\n")
const sdk = T.SdkRules({cwd:".",role:"library"}) as any
console.log("priv fn sdk_questions() -> Vec<JevRule> {\n    [")
for (const row of sdk.jevRules.attrs.rules) {
  const files=row.files.map((v:any)=>v.pattern.slice(2))
  console.log("        JevRule {")
  console.log("            id: "+j(row.id)+", files: "+j(files)+",")
  for (const [key,val] of Object.entries({look_for:row.lookFor,violation:row.violation,compliant:row.compliant}))
    console.log("            "+key+": "+j(val)+",")
  if(row.severity) console.log("            severity: .Some(."+title(row.severity)+"),")
  console.log("        },")
}
console.log("    ]\n}\n")
console.log("priv fn sdk_imports() -> Vec<ImportRule> {\n    [")
for(const r of JSON.parse(sdk.importRules.attrs.runner.args[1])){
  console.log("        ImportRule {")
  console.log("            kind: ."+title(r.kind)+", files: .Some("+j(r.files)+"),")
  if(r.packages) console.log("            packages: .Some("+j(r.packages)+"),")
  if(r.callees) console.log("            callees: .Some("+j(r.callees)+"),")
  if(r.includeReferences) console.log("            include_references: .Some(true),")
  console.log("            because: "+j(r.because)+",\n        },")
}
console.log("    ]\n}")
