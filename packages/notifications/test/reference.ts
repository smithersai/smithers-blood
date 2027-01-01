// Bun. Point at Smithers revision ab9230be5 with its normal dependencies.
// Load the actual model, queue, projection and inbox. Substitute an ordered
// in-memory journal so the comparison opens no database and sends nothing.
import { mock } from "bun:test"
import { createHash } from "node:crypto"
import { resolve } from "node:path"

const root = process.argv[2]
if (!root) throw Error("Expected the Smithers repository root")
const base = resolve(root, "packages/smithers")
const src = (path: string) => import(resolve(base, path + ".ts"))
const {Effect, Layer} = await import(Bun.resolveSync("effect", resolve(base, "notifications")))
const {canonicalize} = await import(Bun.resolveSync("@smthrs/canonical", resolve(base, "notifications")))
// Journal reexports afterCommit. This comparison must never reach the database.
mock.module("@smthrs/database/DurableWriter", () => ({afterCommit: () => { throw Error("Unexpected database write") }}))
const Journal = await src("flows/journal/src/Journal")
const JournalEvent = await src("flows/journal/src/JournalEvent")
const Projection = await src("flows/journal/src/Projection")
mock.module("@smthrs/journal", () => ({Journal, JournalEvent, Projection}))
const queue = await src("notifications/src/NotificationQueue")
const state = await src("notifications/src/NotificationState")
const note = await src("notifications/src/Notification")
const inbox = await src("notifications/src/Inbox")
const {derive} = await src("notifications/src/Projection")
const hash = (x: unknown) => createHash("sha256").update(canonicalize(JSON.parse(JSON.stringify(x)))).digest("hex")
const line = (n: number) => n % 2 === 0 ? "root/雪" : "branch 🚀"
function make(i: number) {
  const kind = ["human-steer","human-followup","system-event"][i%3]
  return {
    _tag:kind, id:"n"+i, targetLineageId:line(i), delivery:i%3 === 0 ? "steer" : "queue",
    provenance:{sourceRunId:"run", sourceLineageId:"run", sourceTurn:0, sourceActor:"agent"},
    payload:{turn:i}, ...(kind === "system-event" ? {coalescingKey:"job"} : {})
  }
}

let s = state.empty(7)
const reductions = []
for (let i=0;i<128;i++) {
  const step = state.admit(s,make(i),i)
  s = step.state
  if (i%5===0) s = state.promoteSteers(s,i,line(i)).state
  if (i%7===0) s = state.promoteIds(s,["n"+i,"n"+Math.max(0,i-1)]).state
  if (i%4===0) s = state.promoteQueued(s,line(i)).state
  reductions.push([step.decision,...s.items.map((x:any) => x.notification.id+"/"+x.seq)])
}
console.log("reducers",reductions.length,hash(reductions))

const routes = []
const levels = ["all","attention","muted"]
for (const st of ["working","waiting","needs_you","failed","done"]) {
  for (const first of levels) for (const second of levels) {
    const watchers = [
      {principal:"owner",level:"muted"}, {principal:"guest",level:first}, {principal:"guest",level:second},
      {principal:"hidden",level:"all"}, {principal:"reader",level:second}
    ]
    const mayRead = (p:string) => p !== "hidden"
    routes.push([inbox.route({launcher:"owner",state:st,watchers,mayRead}),inbox.audience(watchers,mayRead)])
  }
}
console.log("inbox",routes.length,hash(routes))

const events:any[] = []
const journal = Journal.makeNoop({
  transact:(effect:unknown) => effect,
  whenCommitted:(effect:unknown) => Effect.as(effect,true),
  entries:({runId,after,eventTypes,limit}:any) => Effect.sync(() => {
    const found = events.filter(e => e.runId===runId && (after===undefined || e.seq>after) &&
      (eventTypes===undefined || eventTypes.includes(e.eventType)))
    return {entries:found.slice(0,limit),hasMore:found.length>limit}
  }),
  emitDurableUnfenced:(input:any) => Effect.sync(() => {
    const seq = events.length
    const prior = events.find(e=>e.runId===input.runId && e.sourceId===input.sourceId && e.sourceSeq===input.sourceSeq)
    if (prior) return {_tag:"Duplicate",seq:prior.seq,sourceSeq:prior.sourceSeq}
    events.push({...input,seq})
    return {_tag:"Accepted",seq,sourceSeq:input.sourceSeq}
  })
})
const trace:any[] = []
for (let i=0;i<4;i++) {
  const live = queue.layerWith({capacity:3}).pipe(Layer.provide(Layer.succeed(Journal.Journal,journal)))
  await Effect.runPromise(Effect.gen(function*() {
    const q = yield* queue.NotificationQueue
    const lineage = line(i)
    const steer = (body:string) => note.humanSteer({id:"s"+i,runId:lineage,actor:"human:owner",payload:{body}})
    const admit = (item:any,v?:number) => q.admit("run",item,v)
    const drain = (name:string, options:any={}) => q.drain({
      runId:"run", targetLineageId:lineage, boundary:name+i, wouldIdle:true, ...options
    })
    trace.push(yield* admit(steer("a"),1))
    trace.push(yield* admit(steer("b"),2))
    trace.push(yield* admit(steer("a"),1))
    trace.push(yield* admit({...make(2+i*12),targetLineageId:lineage}))
    trace.push(yield* admit({...make(5+i*12),targetLineageId:lineage}))
    trace.push(yield* admit({...make(1+i*12),targetLineageId:lineage}))
    trace.push(yield* admit({...make(4+i*12),targetLineageId:lineage}))
    trace.push(yield* drain("empty/",{ids:[]}))
    trace.push(yield* drain("batch/",{ids:["s"+i]}))
    trace.push(yield* drain("batch/"))
    trace.push(yield* admit(steer("too late"),3))
    trace.push(yield* admit({...make(4+i*12),targetLineageId:lineage}))
    trace.push(yield* q.pending("run"))
    trace.push(yield* drain("idle/a/"))
    trace.push(yield* drain("idle/b/"))
    trace.push(yield* drain("idle/c/"))
  }).pipe(Effect.provide(live), Effect.scoped))
}
let replay = derive.initial
const snapshots = []
for (const e of events) {
  replay = await Effect.runPromise(derive.reduce(replay,e))
  snapshots.push(replay)
}
console.log("queue",trace.length,hash(trace))
console.log("journal",events.length,hash(events.map(e=>[e.sourceId,String(e.sourceSeq),e.eventType,hash(e.payload)])))
console.log("projection",snapshots.length,hash(snapshots))
