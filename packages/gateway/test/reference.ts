import { deepStrictEqual as equal } from "node:assert"
import { Effect, Stream } from "effect"
import * as Projections from "@smthrs/gateway/Projections"
import * as Diagnosis from "@smthrs/gateway/Diagnosis"
import { submit } from "./submit"

const plain = value => JSON.parse(JSON.stringify(value))
const run = Effect.runPromise
const env = { capabilities: [], flows: [], budget: {} }
const token = Buffer.from(JSON.stringify(["child", "leaf", "WaitFor/release#2"])).toString("base64url")
const node = (requestId = "gate", digest = "hash") =>
  ({ _tag: "Node", runId: "r", requestId, digest, envelope: env })
const grant = (target = node()) => ({ target, scope: "once", idempotencyKey: "decision-7" })
const root = { runId: "r", flowId: "task", status: "completed", createdAt: 1, updatedAt: 10000 }
const event = (sequence, kind, payload = {}, runId = "r") =>
  ({ sequence, occurredAt: 1000 + sequence * 400, kind, payload, runId })
const native = (n, type, payload) => event(n, "control.engine.event", {
  version: 1, executionId: "e", emittedAtMs: 1000 + n * 100, generation: 1, sequence: n,
  eventType: "flows.engine.node-" + type, payload,
})
const request = { factVersion: 1, runId: "r", requestId: "gate", question: "Allow?\nextra", payload: grant() }
const events = [
  event(1, "control.run.running"),
  event(2, "control.agent.turn-opened", { seat: "worker", at: 0 }),
  event(2, "control.agent.model-settled", { usage: { inputTokens: 88, outputTokens: 9 }, costUsd: 0.02125 }),
  event(2, "control.agent.cell-call-started", { flowName: "read", callId: "read" }),
  event(3, "control.agent.cell-call-started", { flowName: "edit", callId: "edit" }),
  event(4, "control.agent.cell-call-settled", { callId: "edit", flowName: "edit", value: { ok: true } }),
  event(5, "control.agent.cell-call-settled", { callId: "read", flowName: "read", message: "blocked\nmore", outcome: "failure" }),
  event(6, "control.agent.cell-call-settled", { callId: "read", flowName: "read", message: "echo", outcome: "failure" }),
  event(7, "control.approval.approved", { factVersion: 1, tokenId: "gate", approvalTarget: node("gate", "stale") }),
  event(8, "control.approval.requested", request),
  event(8, "control.approval.requested", { ...request, requestId: "bad-incident", payload: grant(node("bad-incident")), incident: {} }),
  event(9, "control.approval.denied", { factVersion: 1, tokenId: "gate", approvalTarget: node() }),
  native(10, "scheduled", { nodeId: "step", kind: "action", attempt: 1 }),
  native(12, "settled", { nodeId: "step", outcome: "built", attempts: 1, action: "edit" }),
  native(12, "scheduled", { nodeId: "invalid", kind: "action", attempt: 1, priority: "high" }),
  native(12, "settled", { nodeId: "invalid", outcome: "built", attempts: 1, action: "invalid" }),
  native(12, "scheduled", { nodeId: "invalid-result", kind: "action", attempt: 1 }),
  native(12, "settled", { nodeId: "invalid-result", outcome: "built", attempts: 1, action: "invalid", result:{} }),
  event(13, "control.agent.resolved", { text: "完成🌙\nmore" }),
  event(14, "control.run.completed", { factVersion: 1, baseline: "created", run: root }),
]
const wait = {
  runId: "leaf", reason: "approval", token, tokenDigest: "wait-digest", name: "release",
  attempt: 2, createdAt: 2000, request: { prompt: "Ship?", options: [true, false] },
}
const histories = [
  { run: root, events },
  { run: { ...root, runId: "leaf", status: "waiting-approval", parentRunId: "parent", pendingWaits: [wait] }, events: [] },
  { run: { ...root, runId: "parent", status: "waiting-approval", pendingWaits: [wait] }, events: [] },
  { run: { ...root, runId: "failure", status: "failed" }, events: [
    event(1, "control.run.completed", {}, "child"),
    event(2, "control.run.failed", { cause: "source_refused: invalid_owner\ncontext", fault: { class: "policy", tag: "task/source_refused" } }, "failure"),
  ] },
]
const selectors = [
  { _tag: "workspace-runs" }, { _tag: "workspace-runs", flowId: "absent" }, { _tag: "approvals" },
  { _tag: "flow-durations", flowId: "task" }, { _tag: "approvals", runId: "parent" },
  { _tag: "run-summary", runId: "failure" }, { _tag: "node-output", runId: "r", nodeId: "call-2" },
  ...["run-summary", "run-events", "run-tree", "transcript", "approvals"].map(_tag => ({ _tag, runId: "r" })),
]
const query = (selector, subscribe = false, after?) => ({ subscribe, request: { selector, after } })
const cursor = (selector, value = 2, offset = 1) => ({
  selector, projection: selector._tag, runId: selector.runId ?? null, value, offset,
})
const eventSelector = { _tag: "run-events", runId: "r" }
const queries = [
  ...selectors.map(s => query(s)),
  ...selectors.filter(s => s.runId === "r").flatMap(s => [query(s, true), query(s, true, cursor(s))]),
  query(eventSelector, false, cursor(eventSelector)),
  query(eventSelector, true, cursor(eventSelector, 11, 0)),
  query(eventSelector, true, cursor(eventSelector, 14, 1)),
  query(eventSelector, true, { ...cursor(eventSelector), runId: "foreign" }),
  query(eventSelector, true, { ...cursor(eventSelector), projection: "unknown" }),
  query(eventSelector, true, cursor({ _tag: "transcript", runId: "r" })),
  query(selectors[0], true, cursor(selectors[0], 0, 0)),
  query(selectors[4], false, cursor(selectors[4])),
  query({ _tag: "run-tree", runId: "missing" }),
]
const principal = { id: "operator", kind: "user", stampedAt: 41 }
const anonymous = { id: "loopback", kind: "anonymous", stampedAt: 19 }
const plan = { _tag: "Plan", planId: "p", digest: "plan", envelope: env }
const approvals = [principal, anonymous].flatMap(actor =>
  [node(), plan, node("release#2", token), node("release#1", token), node("release#2", token + "="), node("release#2", token + "==")].flatMap(target =>
    ["approve", "deny"].flatMap(decision =>
      [undefined, null, false, { value: "yes" }].map(answer =>
        ({ actor, input: { ...grant(target), decision, answer } })
      )
    )
  )
)

const provider = data => ({
  list: ({ filters, limit }) => Effect.succeed({
    _tag: "runs",
    items: data.map(h => h.run).filter(r =>
      Object.entries(filters ?? {}).every(([k, v]) => k === "terminal" ?
        ["failed", "completed", "cancelled"].includes(r.status) === v : v === undefined || r[k] === v)
    ).slice(0, limit),
  }),
  watch: ({ runId, afterSequence }) => Stream.fromArray(
    (data.find(h => h.run.runId === runId)?.events ?? []).filter(e => afterSequence === undefined || e.sequence > afterSequence)
  ),
})
const source = { histories, queries, approvals, now: 12000 }
const blood = data => {
  const result = Bun.spawnSync([process.argv[2]], {
    stdin: Buffer.from(JSON.stringify(data)), stdout: "pipe", stderr: "pipe", maxBuffer: 8 * 1024 * 1024,
  })
  if (result.exitCode !== 0) throw new Error("Blood consumer failed " + result.stderr.toString())
  return JSON.parse(result.stdout.toString())
}
const projected = await run(Projections.make(provider(histories)))
const actual = blood(source)
const verifyDigests = (histories, result) => {
  for (const [i, h] of histories.entries()) {
    const digest = Diagnosis.digest(h.events, h.run.runId)
    equal(result.digests[i], plain(digest))
    equal(result.reports[i], Diagnosis.render(h.run, digest))
    equal(result.results[i], plain(Diagnosis.committedResult(h.events) ?? null))
  }
}
verifyDigests(histories, actual)
for (const [i, action] of queries.entries()) {
  const { selector, after } = action.request
  const task = action.subscribe
    ? Stream.runCollect(projected.subscribe(selector, after))
    : projected.snapshot(selector, after)
  const result = await run(Effect.result(task))
  const expected = result._tag === "Success" ? result.success : {
    _tag: result.failure._tag, code: result.failure.code, message: result.failure.message,
  }
  try { equal(actual.responses[i], plain(expected)) }
  catch (error) { console.error("Projection discrepancy", i, action); throw error }
}

const port = name => input => Effect.succeed({ _tag: "Accepted", receiptId: name, inputBody: JSON.stringify(input) })
const control = { approve: port("approve"), deny: port("deny"), signal: port("signal") }
for (const [i, item] of approvals.entries()) {
  const result = await run(Effect.result(submit(item.input, Effect.succeed(item.actor), control)))
  const expected = result._tag === "Success" ? result.success : {
    _tag: result.failure._tag, code: result.failure.code, message: result.failure.message || undefined, issue: result.failure.issue,
  }
  const response = actual.submissions[i]
  if (response.decision) response.decision.inputBody = JSON.parse(response.decision.inputBody)
  if (expected.decision) expected.decision.inputBody = JSON.parse(expected.decision.inputBody)
  try { equal(response, plain(expected)) }
  catch (error) { console.error("Approval discrepancy", i); throw error }
}
console.log(queries.length, "projection cases,", approvals.length, "approval cases,", histories.length, "digests")

// Generated histories exercise authoritative native overwrites, foreign
// verdicts, repeated refusals, UTF-16, smallest grants and split cursors.
const generated = []
const more = []
for (let i = 0; i < 24; i++) {
  const runId = "case-" + i
  const status = ["accepted", "completed", "cancelled", "failed", "waiting-approval", "running"][i % 6]
  const run = { ...root, runId, status }
  const fact = (n, kind, payload = {}) => event(n, kind, payload, runId)
  const id = "cell-call-v1:" + i.toString(16).padStart(64, "0")
  const flowName = i % 2 ? "edit" : "read"
  const call = (seq, phase, more) => fact(seq, "control.engine.event", {
    version: 1, executionId: runId, sourceSequence: 0, sequence: seq, generation: 0,
    sourceId: "call-fact-v1:" + id + ":" + phase, emittedAtMs: 713 + seq,
    eventType: "flows.harness.call-fact.v1", payload: {
      version: 1, phase, callId: id, flowName,
      ...(i===7?{step:{executionId:"foreign"},runId:"unrelated",outcome:"success"}:{}),
      identity: { runId, frame: 0, cell: "a", ordinal: 1, declaration: "cell", layers: [] }, ...more,
    },
  })
  const events = [
    fact(1,"control.agent.turn-opened",{seat:"seat-" + i, at:500}),
    fact(1,"control.agent.model-settled",{usage:{inputTokens:i,outputTokens:i + 1}, costUsd:[0.000001,0.11225,1.005,12.555][i%4]}),
    fact(2,"control.agent.cell-call-started",{callId:id, flowName:"read"}),
    fact(2,"control.agent.cell-call-settled",{callId:id, flowName:"read",outcome:"failure",message:"legacy"}),
    call(3, "invoked", { input:{i} }),
    call(3, "settled", i % 3 === 0 ? {outcome:"failure", message:"policy\ncontext",value:null} : {outcome:"success",value:[i]}),
    fact(4,"control.agent.resolved",{text:"🐾".repeat(55+i*4)+"\r\nline"}),
    fact(4,"control.agent.resolved",{step:{stepId:"nested"},text:"hidden child"}),
    event(5,"control.run.failed",{cause:"child"},"foreign"),
    fact(6,"control.run."+status,{cause:"reason\nnext",at:60000 + i}),
  ]
  generated.push({ run, events })
  for (const _tag of ["transcript","run-tree","run-summary","node-output"]) {
    const selector = { _tag, runId, ...(_tag === "node-output" ? {nodeId:"call-1"} : {}) }
    more.push(query(selector))
    if (_tag === "transcript" && i < 4) more.push(query(selector,true,cursor(selector,2,1)))
  }
}
for (let i = 0; i < 9; i++) {
  const runId = "tree-" + i
  const run = { ...root, runId, status:"waiting-approval", pendingWaits:[wait] }
  const bound = event(1,"control.engine.bound",{version:1, controlRunId:runId, executionId:"root"},runId)
  const observation = (executionId, generation = 0, sequence = 1) => event(1+sequence, "control.engine.event", {
    version:1, executionId, generation, sequence, emittedAtMs:2000, eventType:"flows.engine.run-decision",
    payload:{ decision:"transitioned", executionFact:{ version:1, baseline:"created", observation:{
      executionId, flowName:"child/"+executionId, status:"suspended", createdAtMs:600, startedAtMs:500,
      finishedAtMs:null, parentRunId:executionId==="leaf"?"root":null, roundOrdinal:0, lineageId:executionId,
      cancelRequestedAtMs:null, treeVersion:1, parentPolicy:i===4 && executionId==="leaf" ? "detach" : "cancel",
      waiting: executionId==="root" ? null : {
        reason:"approval", wakeAtMs:null, tokenDigest:i===2?"other":"wait-digest", point:"release#2",
        request:{ prompt:"Journal question", name:"release" }
      },
    }}},
  },runId)
  const events = [bound,observation("root"),observation("leaf")]
  if (i===1 || i===3 || i===6 || i===7) {
    events.push(event(3,"control.engine.projection-gap",i===6 ? {} : {executionId:"leaf",generation:1},runId))
    if (i===3 || i===7) events.push(observation("leaf", i===7 ? 0 : 1,3))
  }
  if (i===5) events.push(event(4,"control.engine.bound",{version:1,controlRunId:runId,executionId:"other"},runId))
  if (i===8) events.push(event(4,"control.engine.event",{version:1,executionId:"leaf",generation:0,sequence:2,
    eventType:"flows.engine.run-decision",payload:{decision:"transitioned",executionFact:{version:2}}},runId))
  generated.push({run,events})
  more.push(query({_tag:"run-summary",runId}), query({_tag:"approvals",runId}))
}
const extra = blood({histories:generated,queries:more,now:12000,approvals:[]})
verifyDigests(generated, extra)
const moreProjections = await run(Projections.make(provider(generated)))
for (const [i,q] of more.entries()) {
  const { selector, after } = q.request
  const result = await run(q.subscribe ? Stream.runCollect(moreProjections.subscribe(selector, after)) : moreProjections.snapshot(selector))
  try { equal(extra.responses[i],plain(result)) }
  catch(error) { console.error("Generated discrepancy",i,selector); throw error }
}
console.log(more.length,"generated comparisons,",generated.length,"generated diagnoses")
