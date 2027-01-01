// Offline oracle. Pass the absolute path of GitHubProvider.ts at Smithers
// ab9230be5db134584945d7306f01fb7b9ed36cc0, with its Effect dependency.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const path = resolve(process.argv[2])
const sha256 = (text: string | Buffer) => createHash("sha256").update(text).digest("hex")
assert.equal(sha256(readFileSync(path)), "1924c2a077d7bf50757e5ff7968328c0e1f971964387d88c851b115bfedc0980")
const Effect = await import(pathToFileURL(createRequire(path).resolve("effect/Effect")).href)
const { fastForward, ProviderError, restApi } = await import(pathToFileURL(path).href)
const fail = (reason: string, detail: string) => Effect.fail(new ProviderError({ reason, detail }))
async function result(call: unknown) {
  const r = await Effect.runPromise(Effect.result(call))
  return r._tag === "Success" ? r.success : { reason: r.failure.reason, detail: r.failure.detail }
}

const cases = []
for (const first of ["a", "b", "x", null, "offline"]) {
  for (const update of ["ack", "lost", "refused"]) {
    for (const last of ["a", "b", "z", null, "offline"]) {
      let trace = ""
      const api = {
        read(branch: string) {
          assert.equal(branch, "main")
          const head = trace.length === 0 ? first : last
          trace += "R"
          return head === "offline" ? fail("unavailable", "read") : Effect.succeed(head)
        },
        update(branch: string, sha: string) {
          assert.deepEqual([branch, sha], ["main", "b"])
          trace += "W"
          return update === "ack" ? Effect.void : fail(update === "lost" ? "unavailable" : "refused", update)
        },
      }
      const settled = await result(fastForward(api, "main", "a", "b"))
      assert.ok(["R", "RW", "RWR"].includes(trace))
      cases.push([trace, settled])
    }
  }
}
assert.equal(sha256(JSON.stringify(cases)), "36341bceb034ffd89dff4b44c80513ff842a8f096677154148e302945c781fb3")
console.log("fastForward", cases.length, sha256(JSON.stringify(cases)))

// The upstream constructor requires a callback. It always produces an
// empty string. The in-memory transport never reads that header.
const requests = []
let status = 200
let body = "{}"
const api = restApi({
  endpoint: "https://fixture.invalid/api/v3///", owner: "team /#? 雪", repo: "demo !'~*()%",
  token: () => "",
  fetch: async (url: string, init: { method: string, headers: Record<string, string>, body?: string }) => {
    requests.push([init.method, url, init.headers.accept, init.headers["content-type"], init.body ?? null])
    return { status, json: async () => JSON.parse(body) }
  },
})
const branch = "topic/π %?#/leaf!$()*"
body = JSON.stringify({ object: { sha: "a" } })
assert.equal(await result(api.read(branch)), "a")
await result(api.update(branch, "b"))
assert.equal(sha256(JSON.stringify(requests)), "7fecc7887abcc7f57f85c0f6f98b76f72f087aea7d52299488b8af156c44bdb3")
console.log("requests", JSON.stringify(requests), sha256(JSON.stringify(requests)))
const statuses = []
for (status of [200, 201, 204, 301, 403, 404, 409, 422, 429, 500, 503]) {
  const read = await result(api.read("main"))
  const write = await result(api.update("main", "b"))
  statuses.push([read, write ?? null])
}
assert.equal(sha256(JSON.stringify(statuses)), "2a8a37307e1d87b584b746244cc7f655471093b79de77c3d54818749bd81200e")
console.log("statuses", statuses.length, sha256(JSON.stringify(statuses)))
for (body of ["{}", '{"object":{}}', '{"object":{"sha":false}}']) {
  status = 200
  assert.deepEqual(await result(api.read("main")), { reason: "unavailable", detail: "no sha" })
}
body = "not json"
assert.equal((await result(api.read("main"))).reason, "unavailable")
