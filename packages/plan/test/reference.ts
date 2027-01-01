// Compare the real Smithers authoring graph with both native paths.
// Supply the pinned checkout's installed node_modules and smithers-blood.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { resolve } from "node:path"

const dependencies = resolve(process.argv[2])
const binary = resolve(process.argv[3])
const load = (path: string) => import(resolve(dependencies, path))
const N = await load("@smthrs/plan/src/Node.ts")
const P = await load("@smthrs/plan/src/Planned.ts")
const Plan = await load("@smthrs/plan/src/Plan.ts")
const G = await load("@smthrs/flow/src/Graph.ts")
const A = await load("@smthrs/flow/src/Action/make.ts")
const F = await load("@smthrs/flow/src/Flow/make.ts")
const S = await load("effect/dist/Schema.js")
const E = await load("effect/dist/Effect.js")
const D = await load("effect/dist/crypto/Digest.js")

function invoke(operation: string, input: unknown) {
  const result = Bun.spawnSync([binary, "plan", operation], {stdin: Buffer.from(JSON.stringify(input))})
  assert.equal(result.exitCode, 0, result.stderr.toString())
  return JSON.parse(result.stdout.toString())
}
function hash(value: unknown) {
  const encoded = JSON.stringify(value, (_, v) => v && typeof v === "object" && !Array.isArray(v)
    ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v)
  return createHash("sha256").update(encoded).digest("hex")
}

const action = A.make("hello", {
  payload: {name: S.String}, success: S.String, error: S.String, tier: "sealed", implementationVersion: "v1",
})
const person = P.make("root.andThen")
const start = N.succeed({name:"Marta"})
const chain = N.andThen(start, action.call({name:person.name}))
const pairs = N.andThen(start, N.all({
  english: N.priority(action.call({name:person.name}), 3),
  ["__proto__"]: N.succeed(person.name),
}))
const payload = {name:"Jean"}
const body = N.capture({label:"greeting"}, (input: unknown) => action.call(input))
const flow = F.make("welcome", {payload:{name:S.String}, success:S.String, error:S.String, body})
const count = A.make("portable-count-lines", {
  payload: {text: S.String}, success: S.Int, error: S.TaggedStruct("InvalidBuildInput", {}),
  tier: "sealed", implementationVersion: "1",
})
const examples = [
  ["chain", G.build(chain)],
  ["pairs", G.build(pairs)],
  ["inline", G.build(flow, payload)],
  ["failure", G.build(N.fail("declined"))],
  ["tagged", G.build(count.call({text:"one\ntwo"}))],
]
for (const [name, graph] of examples) {
  const request = {planId:"p", flow:"example", nodes:G.drafts(graph)}
  const expected = await E.runPromise(Plan.compile(request).pipe(E.provide(D.layerWebCrypto)))
  const actual = invoke("compile", request)
  assert.deepEqual(actual, JSON.parse(JSON.stringify(expected)))
  invoke("verify", actual)
  const {definition} = invoke("workflow", actual)
  console.log(name, hash(request), hash(definition), actual.digest)
  if (name === "inline" || name === "tagged") console.log(JSON.stringify(request.nodes.at(-1).material.body))
}
