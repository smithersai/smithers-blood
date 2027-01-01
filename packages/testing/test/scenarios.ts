// Synthetic inputs only. Run actual pinned effects and retain the observations
// before handing any data to the Blood subject.
const pins = []
for (const pin of [...Identity.cases, ...Resume.cases]) {
  const observed = []
  await Effect.runPromise(Effect.scoped(Effect.gen(function*() {
    const subject = yield* Memory.make(yield* Memory.makeStore())
    const instrumented = { ...subject }
    for (const operation of ["run", "result", "resume", "journal"]) {
      instrumented[operation] = args => subject[operation](args).pipe(
        Effect.tap(output => Effect.sync(() => observed.push({operation, output}))))
    }
    yield* pin.run(instrumented)
  })))
  pins.push({name:pin.name, observed})
}

const verdict = op => Effect.runSync(Effect.match(op, {
  onSuccess: () => "ok", onFailure: error => error.code
}))
const outcomes = ["completed", "failed", "suspended", "aborted"]
const journal = []
for (let i = 0; i < 192; i++) {
  const entries = Array.from({length: i % 7}, (_, j) => ({
    index: (j * 7 + i) % 4,
    stepKey: ["a", "send", "send", "尾"][(i + j) % 4],
    kind: ["step", "effect", "effect", "step", "race"][(3*i + j) % 5],
    outcome: outcomes[(i + j) % 4],
    value: [null, {idempotencyKey:"k"}, {idempotencyKey:null}, {idempotencyKey:"wrong"}, {k:1, a:[1,true]}, undefined][(i+j) % 6]
  }))
  const actual = structuredClone(entries)
  if (entries.length) {
    const at = i % entries.length
    switch (Math.floor(i/7) % 9) {
      case 0: actual.pop(); break
      case 1: actual[at].stepKey = "changed"; break
      case 2: actual[at].kind = "event"; break
      case 3: actual[at].index = -7; break
      case 4: actual[at].outcome = outcomes[(outcomes.indexOf(actual[at].outcome)+1)%4]; break
      case 5: actual[at].value = entries[at].value === null ? undefined : null; break
      case 6: actual.push({...actual[at]}); break
      case 7: actual.reverse(); break
    }
  }
  const target = ["send", "a", "send", "尾", "missing"][i%5]
  const status = outcomes[(i+1)%4]
  const order = [[], ["send","send"], ["a","尾"], ["send","a"], [target]][(i*3)%5]
  const until = i%6 - 1
  const check = Journals.expectJournal(entries)
  const effect = check.effect(target)
  const results = [check.executed(target), check.executedInOrder(order), check.terminal(status),
    effect.atLeastOnce(), effect.journaledAtMostOnce(), effect.idempotencyKey("k"), effect.exactlyOnce(),
    Divergence.assertNoDivergence(entries, actual)]
  journal.push({
    input:{entries, actual, target, status, order, until},
    expected:{codes:results.map(verdict), prefix:check.prefix(until),
      difference:Option.getOrNull(Divergence.firstDivergence(entries,actual))}
  })
}

const plans = []
for (let i = 0; i < 72; i++) {
  const name = ["Ω", "a -> b", "😀", "", "quote\"", "a\nb"][i%6]
  const material = { version:"flows/key-material/v2", kind:"sealed", body:{ _tag:"Succeed" },
    inputs:[{_tag:"Literal",value:{ n:i, field:"ü", "10":1, "2":2 }}], layers:["é","é","Å","Å"], capabilities:[] }
  const second = { ...material, kind:i%4 === 2 ? "compensable":"sealed", body:{_tag:"ActionCall",name:"output"},
    inputs:[{_tag:"Pending",from:name}, {_tag:"Ref",from:name,path:[]}, {_tag:"Ref",from:name,path:["field"]}],
    capabilities:["fs.write", "fs.read", "fs.read"], effects:{reads:["x,y",{z:true,a:[1,2]}], writes:["out"], removes:[], boundaryMode:"hard"},
    ...(i%3 ? {placement:{_tag:"Remote", "10":"A", "2":"B", region:"west"}} : {}),
    ...(i%5 ? {nondeterministic:false} : {})
  }
  const drafts = [{id:name,material}, {id:"root",material:second}]
  const edges = [{from:name,to:"root"}]
  if (i%7===1) edges.push({...edges[0]})
  const graph = {nodes:drafts.map(draft => ({draft, id:draft.id, kind:draft.material.body._tag, placement:draft.material.placement})),edges}
  const runId = "run-"+(i%3)
  const projected = Plan.fromGraph(graph,{runId})
  const plan = {...projected, envelope:{b:i,a:[true,null]},digest:"d-"+i}
  const snapshot = Plan.render(plan)
  const wanted = i%4 ? "root" : "missing"
  const expectedEdges = i%4 < 2 ? [] : i%4 === 2 ? edges : [{from:"root",to:name}]
  const check = Plans.expectPlan(plan)
  const keys = Plan.keys(graph,{runId})
  const accepted = i%2 ? ["optional.*","a[b]?"] : ["optional/","a[b]*"]
  const gold = i%3 ? keys.root : "drift"
  const assertions = [
    check.contains(wanted), check.nodeCount(i%3), check.edges(expectedEdges,{exact:i%2===1}),
    check.node("root").placement(i%2 ? "Remote":undefined), check.node("root").tier("sealed"),
    check.declaresEffects("root",["write:out"]), check.node("root").mode("hard"), check.node("root").key(gold),
    Plans.expectKeyGoldens(keys,{root:gold}), check.matchesSnapshot(i%2 ? snapshot : "changed"),
    Plans.expectPlans([plan]).covers([name, "optional.slow","a[b]?"],{allowUnreached:accepted}),
    check.envelope(i%2 ? {a:[true,null], b:i} : {a:0})
  ]
  plans.push({input:{drafts,edges,runId,envelope:plan.envelope,digest:plan.digest,wanted,expectedEdges,accepted,gold,
    exact:i%2===1,count:i%3, envelopeCheck:i%2 ? plan.envelope:{a:0}},
    expected:{snapshot, ordered:Plan.make(plan), codes:assertions.map(verdict)}})
}

const replays = []
const req = (modelId, q, variant) => ({
  modelId, system:[{type:"text",text:"system"}], messages:[{role:"user",content:[{type:"text",text:q}]}],
  params:{temperature:0.125,stopSequences:["done"]},tools:[{name:"echo",description:"offline",
    parameters:{ "10":"x", "2":"y", "é":"nfc", "é":"nfd", nested:[true,null,1.25]}, deferred:false}],
  ...(variant ? {toolChoice:"none", serverTools:[{type:"web_search",allowedDomains:["example.invalid"]}]} : {})
})
for (let i=0; i<32; i++) {
  const variant = i%3===1
  const first = req("a", "Q"+i, variant)
  const other = req("b", "Q"+i, variant)
  const next = req("a","Q-next"+i,variant)
  const fixture = {calls:[first,other,next,first].map((request,j)=>({
    request, model:request.modelId,
    events:[{type:"text-delta",id:"block",text:"value-"+j}, ...(j===2 ? []:[{type:"settle",stopReason:"stop"}])],
    ...(j===2 ? {failure:{code:"rate_limited",message:"retry",retryAfterMillis:4}} : {})
  }))}
  const strict = i%2===1
  const requests = [req("a","missing",variant), {...first,modelId:"wrong"}, i%4 ? other : next,
    {...first,cacheKey:"ignore",cacheBoundary:1}, other,next,first,other]
  const model = Effect.runSync(Recorded.make(Effect.runSync(Fixtures.decode(fixture)),{strictRequestOrder:strict}))
  const outcomes = requests.map(request => {
    const events = []
    const exit = Effect.runSyncExit(Stream.runForEach(model.model.stream(request),
      event=>Effect.sync(()=>{events.push(event)})))
    const code = Exit.isSuccess(exit) ? "ok" : Cause.squash(exit.cause).code
    if (!code) throw new Error("Expected a typed failure")
    return {digest:canonicalRequestDigest(request), events, code}
  })
  replays.push({input:{fixture,requests,strict}, expected:{outcomes,open:Effect.runSync(model.controller.unconsumed())}})
}
console.log(JSON.stringify({journal,plans,replays,pins}))
