// Independent oracle for commands_oracle_tests.blood, from a pinned Smithers packages/ci checkout.
import assert from "node:assert/strict"
import { resolve } from "node:path"

const root = process.argv[2]
if (!root) throw Error("Expected <path to Smithers packages/ci>")
const { execute, settleOperation, IDEMPOTENCY_TTL_MS } = await import(resolve(root, "src/factory/Commands.ts"))
const { canonicalDigest: digest } = await import(resolve(root, "src/chain/Math.ts"))
const { store, NOW } = await import(resolve(root, "test/api/fixtures.ts"))
const owner = { id: "owner", scopes: ["read", "manage", "run", "attach", "repair", "queue"] }
const oid = "f".repeat(40)
const cases = [
  ["attach", {key:"a", rev:0, history:"all"}],
  ["sync", {key:"s", rev:0}],
  ["verify", {key:"v", rev:0, oid, cold:true}],
  ["enqueue", {key:"e", rev:0, pr:10, source:oid}],
  ["withdraw", {key:"w", rev:0, pr:10, source:oid}],
  ["retryRepair", {key:"r", rev:0, id:"r7"}],
  ["configure", {key:"c", rev:0, patch:{coldHours:6, confidenceBps:9500}}],
  ["hint", {key:"h", rev:1, text:"private note ⚡"}],
  ["unsilenceCache", {key:"u", rev:2, silenceId:"sil-019", reason:"look"}],
  ["detach", {key:"d", rev:2}],
  ["hint", {key:"z", rev:2, text:null}],
  ["configure", {rev:0, key:"c", patch:{confidenceBps:9500, coldHours:6}}],
  ["configure", {key:"c", rev:0, patch:{confidenceBps:9600}}],
  ["sync", {key:"x", rev:0}],
  ["unsilenceCache", {key:"u2", rev:3, silenceId:"sil-019", reason:"again"}],
]
let line = store()
const trace = cases.map(([name, input], i) => {
  const result = execute(line, owner, name, input, NOW+i, "req"+i)
  line = result.store
  assert.equal(result.outcome.ok, i < 12)
  return digest([result.outcome, result.dispatch])
})
const id = line.operations[1].id
const running = settleOperation(line, id, {state:"running", oid}, NOW+100)
const done = settleOperation(running, id, {state:"done", oid:null}, NOW+101)
const writes = [trace, line.requests, line.operations, line.log, done.operations, done.log].map(v => digest(v))
line = store()
const history = Array.from({length:96}, (_, i) => {
  const actor = {id:"p"+(i%3), scopes:i%17===0 ? ["read"] : owner.scopes}
  const method = i%8===0 ? "configure" : i%7===0 ? "detach" : "sync"
  const input = {key:"k"+(i%5), rev:i%13===0 ? 40 : line.settings.rev,
    ...(method==="configure" ? {patch:{coldHours:1+i%48}} : {})}
  const at = NOW+Math.floor(i/32)*IDEMPOTENCY_TTL_MS+i
  const result = execute(line, actor, method, input, at, "req"+i)
  line = result.store
  return digest([result.outcome, result.dispatch, line.log.seq, line.log.floor])
})
const expiry = [history, line.log, line.requests].map(v => digest(v))
const ids = [["opencode", "main"], ["orchard-press", "side"], ["orchard-juice", "release"]].map(([repo, line]) => {
  const sample = store()
  sample.view = {...sample.view, status:{...sample.view.status, repo, line}}
  return execute(sample, owner, "sync", {key:"s", rev:0}, NOW, "req").outcome.value.id
})
console.log(JSON.stringify({id, ids, writes, expiry}, null, 2))
