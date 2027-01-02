// Offline differential with packages/smithers/flows/artifacts at ab9230be5.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const path = (file: string) => resolve(process.argv[2], file)
for (const [file, hash] of Object.entries({
  "src/RemoteArtifacts.ts": "72a1fc16d2e96f15e6ff59ffec377a1cead9644b40237d25da8d78164b91dcbc",
  "test/Crypto.ts": "5c5ca3977a99e8877fb26a61f40b5df4e9bb16a3852924a710f185fe3960bcc3",
})) assert.equal(createHash("sha256").update(readFileSync(path(file))).digest("hex"), hash, file)

const Remote = await import(path("src/RemoteArtifacts.ts"))
const { sha256, withCrypto, text, bytes } = await import(path("test/Crypto.ts"))
const dependency = (name: string) => import(Bun.resolveSync(name, path("src")))
const E = await dependency("effect/Effect")
const Http = await dependency("effect/http/HttpClient")
const Reply = await dependency("effect/http/HttpClientResponse")

const results: string[] = []
for (const probe of [200, 201, 204, 302, 308, 400, 401, 404, 409, 411, 413, 416, 500, 503]) {
  const calls: string[] = []
  const client = Http.make((q, url) => E.sync(() => {
    const payload = q.body._tag === "Uint8Array" ? text(q.body.body) : ""
    calls.push([q.method, url.pathname, q.headers["content-range"] ?? "", q.headers["content-type"] ?? "", payload].join("|"))
    const n = calls.length
    const status = n === 1 ? 404 : n === 2 ? probe : 200
    const headers = n === 2 ? { range: " bytes=0-1 " } : { "content-length": "6" }
    return Reply.fromWeb(q, new Response(null, { status, headers }))
  }))
  const store = await E.runPromise(Remote.make({ endpoint: "https://cache.invalid", chunkBytes: 2 })
    .pipe(E.provideService(Http.HttpClient, client)))
  const result = await E.runPromise(withCrypto(store.put(bytes("abcdef"))).pipe(E.catch(error => E.succeed(error.code))))
  results.push("status=" + probe, ...calls, result)
}
assert.equal(results.length, 66)
assert.equal(sha256(JSON.stringify(results)), "6a9122b78fc15acfd1f38c39a8fc34a477d57f3d1871069d347d7b5b3cd09584")
console.log("Verified 14 upload probe responses and 66 trace entries")
