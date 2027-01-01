// Generate synthetic inputs for the checked wire decoder. Compare with
// Effect Schema's actual projected value, including dropped extra fields.
import * as App from "../src/index.ts"
import * as Schema from "effect/Schema"

function check(schema: keyof typeof App, value: unknown) {
  const raw = JSON.stringify(value)
  const decode = Schema.decodeUnknownExit(App[schema] as Schema.Top)
  const result = decode(JSON.parse(raw))
  const expected = result._tag === "Success" ? App.canonicalJson(result.value) : null
  console.log(JSON.stringify([JSON.stringify({ schema, raw }), expected]))
}

const post = { _tag: "PostMessage", messageId: "m", author: "a", body: "hi" }
const patch = { _tag: "UpdateMessageMetadata", messageId: "m" }
const step = { id: "i", flow: "f", kind: "step", status: "running" }
const event = { _tag: "MessagePosted", id: "m", author: "a", body: "hi" }
const chat = { id: "m", author: "a", body: "hi", status: "posted", hubSeq: 1 }
const fields = {
  summary: 96,
  phase: 512,
  arc: 512,
  questionId: 256,
  createdAt: 256,
  updatedAt: 256,
  modelId: 256,
  stopReason: 256,
  summaryRevision: 256,
  data: 16384,
  body: 32000,
}
for (const [key, size] of Object.entries(fields)) {
  for (const value of [
    undefined,
    null,
    0,
    "",
    "a".repeat(size),
    "x".repeat(size + 1),
    "💌".repeat(size / 2) + "!",
  ]) {
    const extra = { [key]: value }
    check("Command", { ...post, ...extra })
    check("ChatCommand", { ...patch, ...extra })
    check("DomainEvent", { ...event, ...extra })
    check("Message", { ...chat, ...extra })
  }
}
for (const parts of [
  null,
  [],
  Array(64).fill(step),
  Array(65).fill(step),
  [{ ...step, status: "complete" }],
  [{ ...step, flow: "x".repeat(257) }],
  [{ ...step, id: "z".repeat(257) }],
  [{ ...step, extra: { ignored: 42 } }],
  [{ ...step, kind: undefined }],
  [null],
  [step],
]) {
  check("Command", { ...post, parts })
  check("ChatEvent", { ...event, parts })
  check("MessageRun", { parts })
}
for (const source of [
  null,
  { viewId: "v", event: "e" },
  { viewId: "", event: "" },
  { viewId: 0, event: "" },
  { event: "e" },
  { viewId: "x".repeat(257), event: "" },
  { viewId: "v", event: "a".repeat(257) },
]) {
  check("MessageOrigin", { source })
  check("Command", { ...post, source })
}
for (const key of ["position", "inputTokens", "outputTokens", "noteVersion"]) {
  for (const value of [undefined, null, -1, 0, 0.5, 1, 2 ** 50, Number.MAX_SAFE_INTEGER, 2 ** 53]) {
    const extra = { [key]: value }
    check("Command", { ...post, ...extra })
    check("MessageMetadata", extra)
    check("Chat", { messages: [{ ...chat, ...extra }] })
    check("Envelope", { epoch: 1, origin: "one", commandId: "k", command: { ...patch, ...extra } })
  }
}
const move = { _tag: "MovePlanNode", id: "a", newParent: null, order: 0, expectedRevision: null }
for (const key of ["newParent", "order", "expectedRevision"]) {
  for (const value of [undefined, null, "", -1, 0, 1, 1.5, Number.MAX_SAFE_INTEGER, 2 ** 53]) {
    const command = { ...move, [key]: value }
    check("PlanCommand", command)
    check("Command", command)
    check("Receipt", { origin: "", commandId: "k", command, firstSeq: 1, count: 0 })
  }
}
const uuid = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
const pin = {
  _tag: "SetPin",
  conversationId: uuid,
  personId: "owner",
  messageId: null,
  atMs: 0,
  changedAt: "today",
}
for (const key of ["_tag", "conversationId", "personId", "messageId", "atMs", "changedAt"]) {
  for (const value of [undefined, null, 0, -1, 1, 1.5, 2 ** 53, "", uuid, uuid.toUpperCase(), "wrong"]) {
    check("PinCommand", { ...pin, [key]: value })
    check("PinEvent", { ...pin, _tag: "PinSet", [key]: value })
    check("Pins", { entries: [{ ...pin, hubSeq: 1, [key]: value }] })
  }
}
for (const body of ["", "x".repeat(32000), "x".repeat(32001)]) {
  check("Commit", {
    event: { _tag: "MessageBodyUpdated", id: "m", body },
    epoch: 0,
    hubSeq: 1,
    origin: "",
    commandId: "c",
  })
  check("Replica", {
    epoch: 0,
    cursor: 1,
    confirmed: { plan: App.emptyPlanTree, chat: { messages: [{ ...chat, body }] } },
  })
}
for (const value of ["from-server", 1, -1, null, 2 ** 53]) {
  const node = {
    id: "x",
    parent: null,
    title: "",
    milestone: "M0",
    status: "pending",
    sources: [],
    assumptions: [],
    dodFast: "",
    artifactIds: [],
    order: value,
  }
  const plan = { revision: 0, nodes: { ["__proto__"]: node } }
  check("PlanTree", plan)
  check("ShardState", { ...App.initialShardState, state: { ...App.initialAppState, plan } })
  check("PinEntry", { ...pin, hubSeq: value })
}
check("Command", { ...post, summary: "s", smuggled: true, hubSeq: 99, status: "complete" })
check("Command", { _tag: "UpdateMessageStatus", messageId: "x", status: "failed", summary: "ignored" })
check("AppState", App.initialAppState)
check("PlanEvent", { _tag: "PlanNodeMoved", id: "a", parent: null, order: 1 })
check("MessageNotes", { summary: "some", updatedAt: "today", parts: [step] })
check("MessagePart", step)
check("MessageSource", { viewId: "view", event: "send" })

// Additional reducers absent from the three-replica trace generator.
const calls = []
const rows = []
let state = App.emptyPins
let seq = 0
for (const conversationId of [uuid, "00000000-0000-0000-0000-000000000000"]) {
  for (const atMs of [3, 3, 1, 4, 2, 0, 6, 8]) {
    for (const personId of ["owner", "stranger"]) {
      for (const messageId of [atMs % 2 ? uuid : null, null, uuid]) {
        for (const expected of ["owner", undefined]) {
          const command = { ...pin, _tag: "SetPin", personId, conversationId, atMs, messageId } as const
          const decision = App.decidePin(state, command, expected)
          if (decision._tag === "Accepted") {
            for (const event of decision.events) state = App.evolvePin(state, event, ++seq)
          }
          calls.push({ command, expected })
          rows.push({ decision, state })
        }
      }
    }
  }
}
console.log(
  JSON.stringify([JSON.stringify({ schema: "PinFlow", raw: JSON.stringify(calls) }), App.canonicalHash(rows)]),
)
