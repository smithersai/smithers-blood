import { deepStrictEqual as equal, ok } from "node:assert"
import { ConfigProvider, Effect } from "effect"
import * as upstream from "./upstream.ts"

const plain = data => JSON.parse(JSON.stringify(data))
const resources = {
  database: "CacheDatabase", bucket: "CacheBucket", rateLimit: (_, props) => props,
  metrics: (id, { dataset }) => ({ id, dataset }), container: (_, props) => props,
}
const plan = async ({ config, args, entries }) => {
  const invocation = upstream.invoke(args, config, entries.includes("SandboxWorker.json"))
  const { stage, cacheOnly } = invocation
  const worker = upstream.cacheWorkerOptions(resources)({ stage })
  const provider = ConfigProvider.fromUnknown({ SMITHERS_CACHE_READ_NAMESPACE_PREFIX: config.readNamespacePrefix })
  worker.env.CACHE_READ_NAMESPACE_PREFIX = await Effect.runPromise(worker.env.CACHE_READ_NAMESPACE_PREFIX.parse(provider))
  return plain({
    stack: upstream.stackName, stateKey: upstream.stateObjectKey(stage), invocation,
    database: upstream.cacheDatabaseOptions, bucket: upstream.cacheBucketOptions({ stage, throwaway: cacheOnly }),
    worker, ...cacheOnly ? {} : { sandbox: upstream.sandboxWorkerStageOptions(resources)({ stage }) },
  })
}
const plans = []
const config = { user: "junior", username: "fallback", readNamespacePrefix: "team_7/" }
for (const stage of ["prod", "vibelang", "dev_junior", "a", "test-build", "9", "0_0"]) {
  for (let mask = 0; mask < 32; mask++) {
    const args = ["--", "--stage", stage, "--verbose"]
    if (mask & 1) args.push("--destroy")
    if (mask & 2) args.push("--dry-run")
    if (mask & 4) args.push("--cache-only")
    if (mask & 8) args.push("--allow-destroy=" + stage)
    plans.push({ config, args, entries: mask & 16 ? ["SandboxWorker.json"] : ["CacheWorker.json"] })
  }
}
for (const args of [[], ["--stage=a", "--", "--cache-only"], ["--stage"], ["--stage", "a", "--stage=a"],
  ["--stage="], ["--stage=hello/world"], ["--stage=one.two"], ["--stage=🚴"], ["--stage=-x"], ["--env-file"],
  ["--env-file=empty"], ["--allow-destroy"], ["--dry-run=no"], ["--no-dry-run"], ["--stage=prod", "--destroy", "--allow-destroy=other"]]) {
  plans.push({ config, args, entries: [] })
}
for (const user of ["", "build", "two words"]) for (const username of ["", "backup"]) {
  plans.push({ config: { user, username }, args: ["--dry-run"], entries: [] })
}
for (const prefix of ["", "a/", "-_/","/", "a/b/", "α/", "team", "a /"]) {
  plans.push({ config: { ...config, readNamespacePrefix: prefix }, args: [], entries: [] })
}
const render = files => upstream.renderSnapshot(files)
const trees = []
const file = (...keys) => Object.fromEntries(keys.map((name, i) => [name, String(i)]))
for (const keys of [
  [], ["a.json"], ["a.json/new.json"], ["a.json/x.json/child.json"], ["b.json"], ["a.json/sub/data.json"],
  ["A.json"], ["A.JSON/new.json"], ["other/💡.json"], ["é.json", "é.json"], ["Straße.json", "STRASSE.json"],
  ["pkg.json", "PKG.JSON/child.json"], ["inner/a.json", "INNER/b.json"], ["../foo.json"], ["/x.json"],
  ["f//a.json"], ["dir/./bad.json"], ["dir/../foo.json"], ["node.txt"], ["bad\\part.json"], ["a\u001f.json"],
]) {
  for (const local of [
    { files: [], directories: [], kept: [] },
    { files: ["a.json/x.json/old.json"], directories: ["a.json", "a.json/x.json"], kept: [] },
    { files: ["a.json"], directories: [], kept: [] },
    { files: [], directories: ["a.json"], kept: ["a.json/cache.txt"] },
    { files: [], directories: ["a.json", "a.json/deep"], kept: [] },
    { files: [], directories: ["a.json"], kept: ["b.JSON"] },
  ]) trees.push({ local, body: render(file(...keys)) })
}
const shared = [
  render({}), render({ "prod/cache.json": "hello", "ab_0/t/é.json": "x", "ab_0/y.json": "𝄞", "prod/a.json": "\n" }),
  render({ "two/nested.json": "a", "one/a.json": "🤖" }), render({ "stage.json": "wrong" }),
  render({ "A/state.json": "1", "a/other.json": "2" }), render({ "bad stage/entry.json": "bad" }),
  render({ "good/a.json": "1", "bad/../../test.json": "2" }), "{}", "!", "null",
]
const markers = ["Alive","Unknown","Gone","Vanished","Missing"]
const holders = [[], ...markers.flatMap(a => [[a], ...markers.map(b => [a, b])])]
const stages = ["prod", "example", "vibelang", "release-1", "🐾.測試", "café", "a_b"]
const steps = []
let time = 0
const lease = (key, owner, op) => steps.push({ _tag: "Lease", key, owner, op, now: time })
const put = (key, cobuildId, owner, result, seq) => steps.push({
  _tag: "Put", key, now: time, publication: {
    body: "first " + seq, resultJson: JSON.stringify({ result }), createdAtMs: time,
    recordedRunId: "build", recordedEventSeq: seq, cobuildFence: owner ? { cobuildId, owner } : undefined,
  },
})
for (const terminal of ["finish", "fail"]) {
  const key = "build-" + terminal
  lease(key, "A", "acquire")
  put(key, key, "A", 1, 1)
  put(key, key, "A", 1, 2)
  put(key, key, "A", 2, 3)
  time += 29999
  lease(key, "B", "acquire")
  time += 1
  lease(key, "A", "acquire")
  lease(key, "B", "acquire")
  put(key, key, "A", 1, 4)
  steps.push({ _tag: "Get", key, now: time })
  lease(key, "B", terminal)
  lease(key, "B", terminal)
  lease(key, "C", "acquire")
  time += 3600000
  lease(key, "C", "acquire")
}
for (let i = 0; i < 300; i++) {
  const key = "job-" + (i % 5)
  const owner = "runner-" + (i % 7)
  time += [0, 1, 9, 2000, 29000, 30000, 3600000][i % 7]
  lease(key, owner, ["acquire","renew","acquire","finish","acquire","fail"][i % 6])
  steps.push({ _tag: "Holds", key, owner, now: time })
  put(key, key, i % 13 === 0 ? null : owner, i % 3, i)
  steps.push({ _tag: "Get", key, now: time })
  if (i % 9 === 0) steps.push({ _tag: "Delete", key, fence: i % 2 ? null : { runId: "build", eventSeq: i } })
}
for (let i = 0; i < 15; i++) {
  const key = "object-" + (i % 7)
  steps.push({ _tag: "Store", key, bytes: [0, 255, i] }, { _tag: "Read", key },
    { _tag: "Present", keys: [key, "absent", "object-2", key] })
}

const previous = upstream.legacyStateObjectKey
const backup = upstream.sharedStateBackupKey
const prod = upstream.stateObjectKey("prod")
const existing = upstream.stageSnapshots(shared[1]).find(item => item.stage === "prod").body
const migrations = [
  {}, { [previous]: JSON.stringify({ format: "smithers-alchemy-state-migrated/1" }) },
  { [previous]: shared[1], [backup]: shared[1] }, { [previous]: shared[1], [backup]: shared[0] },
  { [previous]: shared[1], [prod]: existing }, { [previous]: shared[1], [prod]: shared[0] },
  ...shared.map(body => ({ [previous]: body })),
]
const restorations = [
  {}, { [backup]: shared[1], [previous]: shared[1], [prod]: existing },
  { [backup]: shared[1], [previous]: shared[0] },
  { [backup]: shared[1], [previous]: JSON.stringify({ format: "smithers-alchemy-state-migrated/1" }), [prod]: existing },
  { [backup]: shared[1], [prod]: existing }, { [backup]: shared[1], [prod]: shared[0] },
  ...shared.map(body => ({ [backup]: body })),
]
const fixtures = { plans, trees, shared, holders, steps, stages, migrations, restorations }
const proc = Bun.spawnSync([process.argv[2]], {
  stdin: Buffer.from(JSON.stringify(fixtures)), stdout: "pipe", stderr: "pipe", maxBuffer: 8 * 1024 * 1024,
})
if (proc.exitCode !== 0) throw new Error("consumer failed " + proc.stderr.toString())
const actual = JSON.parse(proc.stdout.toString())
equal(actual.instances, upstream.sandboxInstanceTypes)
equal(actual.metrics, stages.map(upstream.metricsDataset))
equal(actual.budgets, stages.map(upstream.budgetNamespaces))

async function check(name, cases, project) {
  equal(actual[name].length, cases.length)
  let accepted = 0
  for (const [i, test] of cases.entries()) {
    let expected
    try { expected = await project(test) }
    catch (error) {
      if (error instanceof ReferenceError || error instanceof SyntaxError) throw error
      expected = null
    }
    if (expected !== null) accepted++
    try { equal(actual[name][i], expected) }
    catch (error) { console.error(name, i, test); throw error }
  }
  ok(accepted > 0 && accepted < cases.length)
  console.log(name, cases.length, "accepted", accepted)
}
await check("plans", plans, plan)
await check("trees", trees, ({local, body}) => upstream.planRestore(local, body))
await check("shared", shared, upstream.stageSnapshots)
await check("migrations", migrations, upstream.migration)
await check("restorations", restorations, upstream.restoration)
for (const [i, attempts] of holders.entries()) {
  let ok = true
  try { await upstream.marker(attempts) } catch (error) {
    if (!error.message.startsWith("Alchemy state ")) throw error
    ok = false
  }
  equal(actual.holders[i], ok)
}
console.log("ownership", holders.length)
const leases = new upstream.MemoryCobuildStore(() => time)
const actions = new upstream.MemoryActionCache(leases)
const content = new upstream.MemoryContentStore()
equal(actual.steps.length, steps.length)
for (const [i, op] of steps.entries()) {
  if (op.now !== undefined) time = op.now
  let expected
  switch (op._tag) {
    case "Lease": expected = await leases.transition(op.key, op.op, op.owner); break
    case "Holds": expected = leases.holds(op.key, op.owner); break
    case "Put": expected = await actions.put(op.key, op.publication); break
    case "Get": expected = await actions.get(op.key); break
    case "Delete": expected = await actions.delete(op.key, op.fence); break
    case "Store": expected = await content.put(op.key, Uint8Array.from(op.bytes)); break
    case "Read": expected = Array.from((await content.get(op.key)).body); break
    case "Present": expected = Array.from(await content.presentDigests(op.keys)); break
  }
  equal(actual.steps[i], expected)
}
console.log("store operations", steps.length)
