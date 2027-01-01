// Reference-only. Run the pinned Http.ts against an in-memory echo host,
// then check the same transcripts as the native guarded Blood tests.
import { strict as assert } from "node:assert"
import { createHash } from "node:crypto"
import { resolve } from "node:path"

const source = process.argv[2]
if (!source) throw Error("Expected <reference packages/ci>")
const http = await import(resolve(source, "src/api/Http.ts"))
const tests = (await Promise.all(["http_oracle_tests", "http_tests"].map(name =>
  Bun.file(new URL(`../src/${name}.blood`, import.meta.url)).text()
))).join("\n")
const base = "https://example.invalid/api/ci/v1/repos/sm%2fith%20%F0%9F%A9%B8/lines/p%2Br%2Fa"
const host = {
  requestId: () => "req_17",
  authenticate: async () => "reader",
  call: async (target: unknown, name: string, input: unknown) => ({
    ok: true, value: { id: "op_17", target, name, input }, rev: 31,
  }),
}

async function send(path: string, method = "GET", body?: string, headers?: Record<string, string>) {
  const request = new Request(base + path, { method, body, headers })
  const response = await http.handle(request, host)
  return snapshot(response)
}

async function snapshot(response: Response) {
  const fields = ["Content-Type", "Cache-Control", "ETag", "Location"].map(k => response.headers.get(k) ?? "")
  return [response.status, ...fields, await response.text(), ""].join("\n")
}

const groups: Record<string, Promise<string>[]> = {}
groups.reads = [
  "/status?ignored=1", "/settings?rev=3", "/revisions/aa%2Fbb?oid=wrong&limit=2&epoch=007",
  "/queue?a=x+y&limit=7&limit=003&empty=", "/repairs?limit=2", "/repairs/r%2B7?id=body&probesAfter=a%3Db",
  "/cache/signals?severity=catastrophic", "/cache/silences?limit=3&activeOnly=false",
  "/operations/o%2F1?key=ignored", "/operations?key=007", "/events?after=003&limit=8",
].map(path => send(path))

const writes = ["/attach", "/sync", "/verify", "/queue", "/queue/00042/withdraw",
  "/repairs/r%2B7/retry", "/hint", "/cache/silences/si%2Fl/unsilence", "/detach", "/settings"]
groups.writes = writes.map(path => send(path, path === "/settings" ? "PATCH" : "POST",
  '{"key":"wrong","rev":999,"id":"body","pr":44,"silenceId":"body"}',
  { "idempotency-key": "attempt-1", "if-match": 'W/"000031"' }))

groups.conditions = ["0", "000012", "999999999999999", "1000000000000000", "true", "false", "-1", "1e2", ""]
  .flatMap(value => [
    send("/events?limit=" + value, "GET", undefined, { "Last-Event-ID": value }),
    send("/events?after=" + value, "GET", undefined, { "Last-Event-ID": "900" }),
    send("/sync", "POST", "", { "If-Match": '"' + value + '"' }),
  ])

groups.invalid = [
  send("/status/"), send("/operations/"), send("/events", "POST"), send("/attach"),
  send("/queue/9999999999/withdraw", "POST"), send("/queue/%34/withdraw", "POST"),
  send("/queue/2/withdraw/extra", "POST"), send("/repairs/a/b/retry", "POST"),
  send("/settings", "POST"), send("/status", "DELETE"),
  ...["null", "[1]", "0", "false", "{", " \t\n", "x".repeat(65537)].map(body => send("/sync", "POST", body)),
]

const codes = ["invalid", "unauthenticated", "denied", "missing", "conflict", "stale", "expired",
  "unsupported", "locked", "limited", "unavailable", "incomplete", "failed", "unknown"]
groups.statuses = codes.map(async code => {
  const error = { code, message: "message", remedy: "remedy", retryable: code === "unavailable",
    request: "req", currentRev: code === "stale" ? 8 : null }
  return snapshot(await http.handle(new Request(base + "/status"), {
    ...host, call: async () => ({ ok: false, error }),
  }))
})

const events = [
  { seq: 2, type: "operation.changed", data: { note: "a\nb" } },
  { seq: 3, type: "sync.progress", data: { done: 1 } },
]
groups.stream = [events, []].map(async items => {
  const request = new Request(base + "/events", { headers: { Accept: "application/json, text/event-stream" } })
  return snapshot(await http.handle(request, {
    ...host, call: async () => ({ ok: true, value: { items, next: 3, more: false }, rev: 31 }),
  }))
})

const exact = JSON.stringify({ v: "🩸".repeat((http.MAX_BODY_BYTES - 8) / 4) })
groups.boundary = [exact, exact + " ", " ".repeat(http.MAX_BODY_BYTES)].map(body => send("/hint", "POST", body))

const transcript = await Promise.all(Object.entries(groups).map(async ([name, calls]) => {
  const text = (await Promise.all(calls)).join("")
  const hash = createHash("sha256").update(text).digest("hex")
  console.log(name, calls.length, hash)
  return hash
}))
for (const hash of transcript) assert.ok(tests.includes(hash), "unmatched Blood oracle " + hash)
