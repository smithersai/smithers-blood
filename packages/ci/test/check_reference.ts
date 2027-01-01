// Run the actual CLI and formatter from Smithers ab9230be against a synthetic
// client. Only these two pinned sources are read. No checkout, installs or jobs.
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const root = process.argv[2]
if (!root) throw Error("Expected the reference packages/ci directory")
const hash = (s: string) => createHash("sha256").update(s).digest("hex")
function pinned(file: string, expected: string, start: string) {
  const source = readFileSync(resolve(root, "src/cli", file), "utf8")
  if (hash(source) !== expected || !source.includes(start)) throw Error("Unexpected reference " + file)
  return source.slice(source.indexOf(start))
}

// Drop the original host imports, leaving runFactory, dispatch and the
// string templates unchanged. The substitute has no real Git or worker.
const cli = pinned("FactoryCli.ts", "a6827ca28dd1edff5e354d01faabe7319d5a8f9f1f37b8f2b55949b5dd84972a", "interface Parsed {")
const text = pinned("FactoryText.ts", "91bb93f8e4333baa9d4c9892c08e7c6a276552315f9e1fd7a9f02c6e90430c5d", "export const short =")
const host = `
let client
export const install = (value) => { client = value }
const open = async () => client
const git = (args) => client.resolve(args)
const Effect = { runPromise: async (x) => x, orElseSucceed: (x) => x }
const randomUUID = () => "replay"
class FactoryError extends Error {}
`
const code = new Bun.Transpiler({loader: "ts"}).transformSync([host, text, cli].join("\n"))
const { install, runFactory } = await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"))

const head = "a".repeat(40)
const other = "b".repeat(64)
const stamp = "2026-01-01T00:00:00.000Z"
const counts = {required: 3, passedFresh: 2, reused: 1, failed: 0, incomplete: 0}
const revision = {
  oid: head, epoch: 2, stepId: "step", parents: [],
  originalDecision: {id:"dec", stepId:"step", epoch:2, at:stamp, kind:"full_only", reason:"ordinary", model:null, why:"全量 🩸"},
  verification:"not_requested", proof:null, includedIn:null, counts,
  checks: {items:[], next:null, asOf:9}, blockers:[], repair:null, replacement:null, reproduceCmd:"smithers-ci verify HEAD --wait"
}
const rows: string[][] = []
for (const args of [["check","--unsafe"], ["verify"], ["verify","HEAD","--cold","--wait"], ["verify",other], ["verify","branch"]]) {
  for (const json of [false,true]) for (const state of ["accepted","running","done","failed","blocked","unknown"]) {
    for (const evidence of state === "done" ? ["none","warm","cold","wrong"] : ["none"]) {
      const oid = args[1] === other || args[1] === "branch" ? other : head
      const cold = evidence === "cold"
      const issue = state === "blocked" ? {code:"no_checks", message:"No checks.", remedy:"Add a test."}
        : state === "failed" ? {code:"failed_check", message:"Test failed.", remedy:"Fix it."} : null
      const proof = evidence === "none" ? null : {
        id:"receipt", oid:evidence === "wrong" ? (oid === head ? other : head) : oid, epoch:2,
        plan:"c".repeat(64), verifiedAt:stamp, cold,
        counts:cold ? {...counts, passedFresh:3, reused:0} : counts
      }
      const op = {id:"op_1",key:"replay",rev:11,seq:9,oid,state,issue,proof,repair:null}
      let started = "", drained = false, operation = "", inspect = "", stdout = ""
      install({
        resolve: (a: string[]) => {
          if (a.join(" ") === "rev-parse --verify -q HEAD^{commit}") return head
          if (a.join(" ") === "rev-parse --verify -q branch^{commit}") return other
          throw Error("unexpected lookup")
        },
        settings: async () => ({rev:11}),
        verify: async (input: unknown) => {
          if (started) throw Error("duplicate dispatch")
          started = JSON.stringify(input)
          return {...op, state:"accepted", seq:7, issue:null, proof:null}
        },
        drain: async () => { drained = true },
        operation: async (input: unknown) => {
          if (!drained) throw Error("no wait")
          operation = JSON.stringify(input)
          return op
        },
        inspect: async (input: unknown) => { inspect = JSON.stringify(input); return revision },
        close: async () => {}
      })
      const exit = await runFactory(json ? [...args,"--json"] : args, ".", {}, {
        stdout: {write: (s: string) => { stdout += s }},
        stderr: {write: () => { throw Error("unexpected diagnostic") }}
      })
      if (!stdout.endsWith("\n")) throw Error("missing newline")
      rows.push([started, operation, inspect, String(exit), stdout.slice(0,-1)])
    }
  }
}
console.log(rows.length, hash(JSON.stringify(rows)))
