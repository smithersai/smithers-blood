// Original effects run on local TanStack DB, with only synthetic data.
const Note = Schema.Struct({ id: Schema.String, n: Schema.Int, text: Schema.String })
const row = (id, n) => ({ id, n, text: id })
const plain = ({ id, n, text }) => ({ id, n, text })
const run = effect => Effect.runPromise(Effect.scoped(effect))
const key = value => ({ kind: "text", value })
const ids = ["a", "b", "🚀", "ﬀ", "e\u0301", "é", "\"", "x\n", "ß", "五"]
let seed = 2743
const pick = n => ((seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) >>> 5) % n
const choose = () => ids[pick(ids.length)]
const reported = ({ type, key: id, value, previousValue }) => ({
  type, key: key(id), value: plain(value), ...(previousValue !== undefined && { previousValue: plain(previousValue) })
})

const sessions = []
for (let i = 0; i < 40; i++) {
  const initial = [row("ﬀ", 4), row("a", 1), row("🚀", 3), row("b", 2)]
  const actions = [
    { op: "insert", rows: [row("y", 9), row("e", 8)] },
    { op: "update", id: "a", row: row("a", 5) },
    { op: "update", id: "a", row: row("a", 5) },
    { op: "update", id: "a", row: row("renamed", 7) },
    { op: "delete", ids: ["b", "missing"] },
    { op: "insert", rows: [row("z", 6), row("z", 7)] },
    { op: "delete", ids: [] },
    { op: "insert", rows: [] },
  ]
  for (let k = 0; k < 12; k++) {
    const id = choose()
    const n = 10 + k * 2
    actions.push([
      { op: "insert", rows: [row(id, n)] },
      { op: "delete", ids: [id] },
      { op: "update", id, row: row(id, n) },
      { op: "insert", rows: [row(id, n), row(choose(), n + 1)] },
      { op: "delete", ids: [id, choose()] },
    ][pick(5)])
  }
  const window = { offset: pick(4), limit: pick(4) + 1 }
  const expected = await run(Effect.gen(function*() {
    const col = yield* Collection.local({ id: "c" + i, schema: Note, getKey: r => r.id, initialData: initial })
    yield* col.preload
    const changes = []
    const sub = col.tanstack.subscribeChanges(batch => changes.push(batch.map(reported)), { includeInitialState: true })
    const query = yield* LiveQuery.make(q => q.from({ x: col.tanstack }).where(({ x }) => Query.gte(x.n, 2))
      .orderBy(({ x }) => x.n, "desc").limit(4))
    yield* query.preload
    const steps = []
    for (const a of actions) {
      const op = a.op === "insert" ? col.insert(a.rows) : a.op === "delete" ? col.delete(a.ids)
        : col.update(a.id, draft => { Object.assign(draft, a.row) })
      const exit = yield* Effect.exit(op)
      if (Exit.isSuccess(exit)) yield* exit.value.persisted
      const err = Exit.isFailure(exit) ? Cause.squash(exit.cause) : undefined
      steps.push({ code: err?._tag ?? null, operation: err?.operation ?? null, synced: yield* col.isSynced("a"),
        rows: (yield* col.toArray).map(plain), ranked: (yield* query.toArray).map(plain) })
    }
    yield* query.setWindow(window)
    const page = (yield* query.toArray).map(plain)
    sub.unsubscribe()
    return { steps, changes, page }
  }))
  sessions.push({ input: { initial, actions, window }, expected })
}

const journals = []
for (let i = 0; i < 24; i++) {
  const batches = [{ snapshot: true, through: i, changes: [{ type: "insert", value: row("a", 1) }] }]
  for (let j = 1; j < 9; j++) {
    const id = choose()
    const update = pick(3) === 0 ? { type: "delete", key: id } : { type: "update", value: row(id, j + 1) }
    batches.push({ snapshot: pick(7) === 0, through: i + 2 * j, changes: [update] })
  }
  const expected = await run(Effect.gen(function*() {
    const j = yield* Journal.make({ id: "j" + i, schema: Note, getKey: r => r.id,
      source: { batches: Stream.fromIterable(batches), submit: () => Effect.die("unexpected write") } })
    yield* j.preload
    yield* j.initialSync
    const end = yield* Effect.exit(j.reached(999))
    if (Exit.isSuccess(end)) throw Error("empty cursor unexpectedly reached")
    const stopped = Cause.squash(end.cause)
    return { committed: yield* j.committed, rows: (yield* j.toArray).map(plain), code: stopped._tag,
      reason: stopped.reason }
  }))
  const input = batches.map(b => ({ ...b, changes: b.changes.map(c => c.type === "delete" ? { ...c, key: key(c.key) } : c) }))
  journals.push({ input, expected })
}

const registries = []
for (let i = 0; i < 128; i++) {
  const id = choose() + i
  const stores = [
    { id, kind: "synced", family: true, schemaVersion: i + 1, retired: false },
    { id: "🖊" + choose(), kind: "local", family: false, schemaVersion: 2, retired: false },
    { id: "previous", kind: "local", family: false, schemaVersion: 3, retired: true },
  ]
  const payloads = [{ key: choose(), schemaVersion: 2, unstamped: 1 + pick(2) }]
  if (i % 8 === 1) stores[1].id = id + ":member"
  if (i % 8 === 2) stores[2].id = id
  if (i % 8 === 3) payloads.push({ ...payloads[0] })
  if (i % 8 === 4) payloads[0].unstamped = 3
  if (i % 2) stores.reverse()
  const name = [id, id + ":member", id + "Suffix", "previous"][pick(4)]
  let expected
  try {
    const reg = Migrations.registry({
      stores: stores.filter(s => !s.retired).map(s => ({ ...s, _tag: s.kind === "local" ? "Local" : "Synced" })),
      retired: stores.filter(s => s.retired).map(s => ({ ...s, _tag: "Retired" })),
      outbox: { payloads, mutations: [], unstamped: Object.fromEntries(payloads.map(p => [p.key, p.unstamped])) }
    })
    const d = Migrations.declarationOf(reg, name)
    expected = { epoch: reg.epoch, store: d?.id ?? null,
      code: Migrations.declared(reg, name, "synced", i + 1)?._tag ?? null }
  } catch (error) {
    if (error._tag !== "InvalidDeclaration") throw error
    expected = { epoch: null, store: null, code: error._tag }
  }
  registries.push({ input: { stores, payloads, name, version: i + 1 }, expected })
}

const locks = []
const doc = schema => JSON.stringify(toJsonSchemaDocument(Schema.toRepresentation(Schema.toCodecJson(schema))))
const V1 = Schema.Struct({ id: Schema.String, title: Schema.String })
const V2 = Schema.Struct({ title: Schema.String, id: Schema.String, suffix: Schema.optional(Schema.String) })
const V3 = Schema.Struct({ id: Schema.String, title: Schema.String, count: Schema.Number })
const flag = Schema.Struct({ active: Schema.Boolean, choice: Schema.Literals(["b", "a"]) })
const initialReg = Migrations.registry({
  stores: [
    { id: "history", _tag: "Local", first: 1, schemaVersion: 2, versions: [V1, V2] },
    { id: "feeds", _tag: "Synced", family: true, schemaVersion: 1, schema: flag },
    { id: "legacy", _tag: "Local", first: 1, schemaVersion: 1, versions: [V1] },
  ],
  outbox: { payloads: [{ key: "events", versions: [Note], schemaVersion: 1 }], mutations: ["old", "upload"] }
})
const previous = Migrations.snapshot(Migrations.lock(initialReg, undefined).lock)
for (let i = 0; i < 48; i++) {
  const versions = [[V1, V2, V3], [V2, V2], [V1, V3], [V1], [V2], [V1, V2]][i % 6]
  const first = i % 6 === 4 ? 2 : 1
  const prior = i % 11 === 0 ? { stores: {}, payloads: {}, mutations: [] } : previous
  const stores = [
    { id: "history", _tag: "Local", first, schemaVersion: first + versions.length - 1, versions, discard: i > 24 },
    { id: "feeds", _tag: "Synced", family: true, schemaVersion: i % 3 === 0 ? 2 : 1, schema: i % 4 === 0 ? Note : flag }
  ]
  const retired = i % 7 === 1 ? [] : [{ id: "legacy", _tag: "Retired",
    kind: i % 7 === 2 ? "synced" : "local", family: false, schemaVersion: 1 }]
  const payloads = i % 7 === 3 ? [] : [{ key: "events", versions: [Note], schemaVersion: 1 }]
  const mutations = ["upload", "push", "push"]
  const renamed = i % 8 ? { old: "push" } : {}
  const reg = Migrations.registry({ stores, retired, outbox: { payloads, mutations, renamed } })
  const input = {
    stores: [...stores.map(d => ({ id: d.id, kind: d._tag.toLowerCase(), family: !!d.family, schemaVersion: d.schemaVersion })),
      ...retired.map(({ _tag, ...d }) => ({ ...d, retired: true }))],
    payloads: payloads.map(p => ({ key: p.key, schemaVersion: p.schemaVersion })),
    histories: {
      stores: Object.fromEntries(stores.map(s => [s.id, { first: s.first ?? s.schemaVersion, discard: !!s.discard,
        versions: (s.versions ?? [s.schema]).map(doc) }])),
      payloads: Object.fromEntries(payloads.map(p => [p.key, { first: 1, versions: p.versions.map(doc) }])),
      mutations, renamed: Object.keys(renamed)
    }, recorded: prior
  }
  const problems = Migrations.check(reg, prior)
  const next = Migrations.lock(reg, prior)
  const proposed = next.refused.length === 0 ? Migrations.snapshot(next.lock) : null
  locks.push({ input, expected: { problems, proposed } })
}
// Resolve receipts in a deliberately different order from their arrival.
// One scheduler turn settles all runnable promise handlers. No timing races.
const receipts = []
for (let i = 0; i < 48; i++) {
  const count = 2 + pick(9)
  const waits = Array.from({ length: count }, () => Promise.withResolvers())
  const order = Array.from({ length: count }, (_, k) => k + 1)
  for (let pos = order.length - 1; pos > 0; pos--) {
    const other = pick(pos + 1)
    ;[order[pos], order[other]] = [order[other], order[pos]]
  }
  const rejected = i % 3 ? 0 : 1 + pick(count)
  let committed = 0
  let failed = false
  const queue = applications(through => { committed = through }, () => { failed = true })
  waits.forEach((wait, index) => queue.observe(index + 1, wait.promise))
  const expected = []
  for (const n of order) {
    if (n === rejected) waits[n - 1].reject(new Error("synthetic failed installation"))
    else waits[n - 1].resolve()
    await new Promise(resolve => setImmediate(resolve))
    expected.push({ committed, failed })
  }
  await queue.drain()
  receipts.push({ input: { order, rejected }, expected })
}
console.log(JSON.stringify({ sessions, journals, registries, locks, receipts }))
