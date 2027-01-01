// Every request is served by the injected in-memory Effect. The URL only
// exercises the live and subset query-parameter parsing in Request.ts.
const now = Date.parse("2026-11-02T10:00:00Z")
const samples = []
const changes = { key: "x", value: { id: "x" }, headers: { operation: "insert" } }
const meta = { xmin: "2", xmax: "32", xip_list: ["3", "7"] }
const done = { headers: { control: "up-to-date" } }
const ordinary = JSON.stringify([changes, done])
const subset = JSON.stringify({ metadata: meta, data: [changes] })
const complete = { handle: "h", offset: "99_0", schema: "{}", cursor: "03" }
const attempt = async input => {
  const { mode, response, failure } = input
  const events = []
  let accepted = "preserve"
  let validated = 0
  const headers = {}
  for (const key of ["handle", "offset", "schema", "cursor"]) {
    if (response[key] !== undefined) headers["electric-" + key] = response[key]
  }
  return Effect.runPromise(Effect.gen(function*() {
    const { request } = yield* requests({ id: "notes", retry: Schedule.recurs(0),
      onValidatedResponse: () => Effect.sync(() => { validated++ }) },
      { request: () => failure ? Effect.fail(new RequestFailed({ status: input.sourceStatus })) : Effect.sync(() =>
        new Response([204, 205, 304].includes(response.status) ? null : response.body, { status: response.status, headers })) },
      event => Effect.sync(() => events.push(event)),
      cursor => { accepted = cursor === undefined ? "clear" : "accept" })
    const query = mode === "live" ? "live=true" : mode === "subset" ? "subset__limit=2" : "offset=-1"
    const result = yield* Effect.exit(request("https://fixture.invalid/shape?" + query, {}))
    const outcome = Exit.isSuccess(result) ? result.value.ok ? "Validated" : "Http" : Cause.squash(result.cause)._tag
    return { events, accepted, validated, outcome }
  }))
}
for (const mode of ["log", "live", "subset"]) {
  for (const sourceStatus of [403, 429, 503]) {
    const input = { mode, response: { status: sourceStatus }, failure: true, sourceStatus }
    samples.push({ input, expected: await attempt(input) })
  }
  for (const status of [200, 201, 204, 304, 403, 409, 429, 503]) {
    for (const missing of ["none", "schema", "cursor", "handle", "offset", "body", "transport", "wrong"]) {
      const response = { ...complete, status, body: mode === "subset" ? subset : ordinary }
      if (missing === "body") response.body = "[{"
      else if (missing === "wrong") response.body = mode === "subset" ? ordinary : subset
      else delete response[missing]
      const input = { mode, response, failure: missing === "transport" }
      samples.push({ input, expected: await attempt(input) })
    }
  }
}
const batches = []
const batch = (value, subset = false) => {
  const body = typeof value === "string" ? value : JSON.stringify(value)
  batches.push({ input: { body, subset }, expected: rowsIn(body, subset) ?? null })
}
const head = [
  { control: "snapshot-end", ...meta }, { control: "subset-end" }, { control: "must-refetch" },
  { control: "up-to-date", global_last_seen_lsn: "18446744073709551615" },
  { event: "move-in", patterns: [{ pos: 0, value: "a" }] }, { event: "move-out", patterns: [] }
]
for (const invalid of ["", "[", "true", "false", "null", "3", "{}", "[{}]", "[]", "[[1]]"]) batch(invalid)
for (const headers of head) {
  batch([changes, { headers }])
  batch([{ headers }, done], true)
  for (const key in headers) for (const v of [null, true, [], 2, "x", {}]) {
    batch([changes, { headers: { ...headers, [key]: v } }, done])
  }
}
for (const k of ["operation","control","event","lsn","txids","tags","removed_tags","active_conditions","extra"]) {
  for (const v of [null,"",1.5,"0","bad","insert","update","delete",{},false,[true],[],[1],[1.5],[-1],["ok"]]) {
    const message = { ...changes, headers: { operation:"update", [k]:v } }
    batch([done,message])
    batch({ metadata:meta, data:[message] },true)
  }
}
for (const k of ["xmin","xmax","xip_list","snapshot_mark"]) {
  for (const v of [null, "0", "-1", "bad", 0, 2, [], ["1"], [2], true]) batch({ metadata:{...meta,[k]:v}, data:[] },true)
}
for (const k of ["key","value","old_value","headers"]) {
  for (const v of [null, [], {}, false, "", "a", {control:"up-to-date"}]) batch([{ ...changes, [k]: v }])
}
const dates = []
const retry = (header, nowMs = now) => dates.push({ input:{ header, now:nowMs }, expected:SyncPolicy.retryAfterMs(header,nowMs) ?? null })
for (const text of ["", " \t 8 \n", "5s", "0", "-1", "0005", "60", "65", "9".repeat(80), "soon",
  "Mon, 02 Nov 2026 10:00:30 GMT", "Monday, 02-Nov-26 10:00:30 GMT", "Mon Nov  2 10:00:30 2026",
  "Sunday, 06-Nov-94 08:49:37 GMT", "Tue, 02 Nov 2026 10:00:30 GMT", "Mon, 31 Feb 2026 10:00:30 GMT",
  "Mon, 02 Nov 2026 10:00:30 UTC", "Sun, 31 Dec 2023 23:59:59 GMT", "Mon Nov 32 10:00:30 2026"]) retry(text)
for (let i = 0; i < 120; i++) {
  const base = Date.UTC(1971 + i, i % 12, i % 28 + 1, 23, 59, 45, i * 8)
  const http = new Date(base + ((i * 31) % 100 - 20) * 1000).toUTCString()
  retry(http, base)
  retry(http.replace(/^\w{3}/, "Xxx"), base)
}

// Run the original buffered projection. Neither an HTTP client nor a server
// is constructed. Synthetic values contain deliberately stale old_value fields.
const guards = []
const project = async input => {
  let reason = null
  const bytes = new TextEncoder().encode(input.body)
  const headers = { "electric-handle": "h", "electric-offset": "4_0", "electric-cursor": "cur", etag: "drop" }
  const result = await Effect.runPromise(proxyResponse({
    response: {
      status: input.status, headers,
      stream: Stream.fromIterable([bytes.slice(0, input.cut), bytes.slice(input.cut)])
    },
    rowAccess: {
      keyColumns: input.keys,
      validate: input.validation === "failed" ? Effect.fail("fixture") : Effect.succeed(input.validation === "current"),
      allows: row => row.visible === true,
      retryIfDenied: row => row.retry === true,
    },
    limit: input.limit, keeps: false, correlationId: "offline",
    ownHeaders: { "cache-control": "private, no-store" },
    ended: (status, upstream, outcome, why) => Effect.sync(() => { reason = why ?? null }),
    record: () => Effect.void,
  }))
  const body = result.body._tag === "Uint8Array" ? JSON.parse(new TextDecoder().decode(result.body.body)) : null
  return { status: result.status, body, reason, retry: result.headers["retry-after"] ?? null,
    offset: result.headers["electric-offset"] ?? null, cache: result.headers["cache-control"] }
}
const item = (operation, value) => ({ key: "opaque", headers: { operation }, value, old_value: { text: "stale" } })
const granted = item("insert", { id: "🚀", team: "T", text: "shown", visible: true })
const denied = item("update", { id: "x", team: "T", text: "private" })
const removal = item("delete", { id: "q", team: "T", text: "private" })
const signal = { ...done, old_value: { text: "stale" } }
const full = JSON.stringify([granted, denied, removal, signal])
const guardedCases = [
  full, "[]", "{}", "not JSON", JSON.stringify([removal]),
  JSON.stringify([granted, item("insert", { id: "x", team: "T", retry: true }), done]),
  JSON.stringify([granted, item("insert", { team: "T", visible: true })]),
  JSON.stringify([granted, { headers: { control: "invalid" }}]),
  JSON.stringify([granted, { ...done, value: { text: "should not pass" }}]),
  JSON.stringify([item("update", { id: "x", team: "T", visible: true, text: "🐚" })]),
  JSON.stringify([denied, done]), JSON.stringify([item("delete",{ id: null, team: "x" })]),
]
for (const validation of ["current", "superseded", "failed"]) {
  for (const status of [200, 204, 205, 304, 206, 201]) {
    for (let i = 0; i < guardedCases.length; i++) {
      const body = guardedCases[i]
      const size = new TextEncoder().encode(body).length
      const input = { status, validation, body, keys: ["team", "id"], limit: size, cut: 1 + i % size }
      guards.push({ input, expected: await project(input) })
    }
  }
}
for (const keys of [["id"], [], ["team", "id"], ["missing"]]) {
  for (const extra of [-1, 0, 1]) {
    const input = { status: 200, validation: "current", body: full, keys,
      limit: new TextEncoder().encode(full).length + extra, cut: full.indexOf("🚀") + 1 }
    guards.push({ input, expected: await project(input) })
  }
}
console.log(JSON.stringify({ requests: samples, batches, dates, guards }))
