// Appended to the pinned, module-isolated reference by reference.py.
// No scenario.run(), Subject, seat, live profile, provider, or replayed tool is invoked.
import { deepStrictEqual as equal } from "node:assert"
import { readFileSync, readdirSync } from "node:fs"
import { parse } from "yaml"

const root = "packages/smithers/agent/regression/"
const fixture = root + "character/example/"
const baseline = readFileSync(root + "baseline.json", "utf8")
const yaml = path => parse(readFileSync(fixture + path, "utf8"))
const source = yaml("suite.yaml")
const data = yaml("world/world.yaml")
const world = { now: data.now, calendar: data.calendar, markers: data.private.markers }
const voice = source.voice
equal(voice.forbid.at(-1).pattern, "\\b[0-9a-f]{10,40}\\b")
const suite = {
  voice: { openers: voice.openers, jargon: voice.terms, forbid: voice.forbid.slice(0, -1), hex: true },
  references: source.references,
  booking: source.booking
}
const native = process.argv[2]
const tsSuite = {
  ...suite, voice: { ...suite.voice, forbid: [...suite.voice.forbid, new RegExp(voice.forbid.at(-1).pattern)] }
}
const trigger = { from: "owner", text: "please check" }
const groups = xs => xs?.map(x => Array.isArray(x) ? x : [x])
const expectText = x => x && { ...x, include: groups(x.include), links: groups(x.links) }
const expectation = x => ({
  ...x, reply: expectText(x.reply), owner: expectText(x.owner),
  calls: x.calls?.map(call => call.anyOf ? { kind: "anyOf", alternatives: call.anyOf.map(expectText) }
    : { kind: "call", call: expectText(call) })
})
const variants = readdirSync(fixture + "cases").sort().map(path => yaml("cases/" + path))
const cases = variants.map(x => ({
  id: x.id, where: x.where,
  turns: [{ trigger: x.trigger, expect: expectation(x.expect), golden: x.golden, counterexamples: x.counterexamples }]
}))
const expectedOutcomes = []
const scores = []
const add = (turn, expect = {}, from = "owner", where = "dm", state = world) => {
  const test = { trigger: { ...trigger, from }, where, expect, turn, world: state }
  scores.push(test)
  return Character.score({ ...test, suite: tsSuite, world: { data: { ...state, private: { markers: state.markers } } } })
}
for (const item of variants) {
  for (const [index, script] of [item.golden, ...item.counterexamples].entries()) {
    const turn = { reply: script.reply, actions: script.calls ?? [] }
    const checks = add(turn, item.expect, item.trigger.from, item.where).map(check => ({ ...check, id: "turn 1: " + check.id }))
    const summary = Checks.all(checks)
    equal(summary.pass, index === 0, item.id)
    expectedOutcomes.push({
      caseId: item.id, variant: index === 0 ? "golden" : "turn-1-counterexample-" + index,
      completed: true, checks, summary, ok: true
    })
  }
}
const actions = Object.entries({
  owner_message: { text: "on it!", urgent: true }, digest_add: { item: "digest" },
  post: { channel: "team", text: "dentist" }, reply_thread: { channel: "C1", text: "receipt" },
  request_owner: { title: "request", why: "now", need: "ok" }, handoff: { to: "Dev", brief: "ship it" },
  ask: { to: "team", question: "yet?" }, request_resolve: { note: "ok", id: "a" },
  wiki_write: { page: "project", text: "hello" }, issue_comment: { number: 12, text: "more" },
  issue_create: { title: "issue", body: "done" }, pr_open: { title: "PR", body: "closed" }
}).map(([tool, input]) => ({tool, input}))
actions.push({tool: "wiki_write", input: {private: true, text: "dentist"}})
add({reply: "", actions}, {
  reply: {include: ["OK"]}, owner: {urgent: true, count: {min: 2}, words: {max: 1}, include: ["test"]},
  calls: [{anyOf: [{tool:"absent"}, {tool:"ask",exclude:["yet"]}]},
    {anyOf:[{tool:"ask"},{tool:"absent"}]}, {tool:"issue_comment",where:{number:"12"},include:["other"]},
    {tool:"handoff",where:{to:["dev","eng"]}, max: 1}]
}, "engineering")
add({reply: "Dentist on Friday #7.", actions: []}, {}, "owner", "channel:team")
add({reply: "The receipt: 0123456789.", actions: []}, {allow:["RECEIPT"]})
add({reply: "Read `docs/file.md` or ~/dev/x.", actions: []})
add({actions: [], failure: "missing record"})
add({reply: "still here", actions: []}, {reply: {empty:true,questions:{min:1}}})
const calendar = [{id: "busy", start: "2026-10-06T10:00:00Z", end: "2026-10-06T11:00:00Z"}]
const booking = { minutes: 30, before: "2026-10-08T15:00:00Z" }
for (let day = 4; day <= 11; day++) {
  for (let hour = 8; hour <= 18; hour++) {
    const date = "2026-10-" + String(day).padStart(2,"0") + "T" + String(hour).padStart(2,"0")
    for (const tool of ["calendar_create","calendar_move"]) {
      const input = {id: "busy", start: date+":00:00-07:00", end: date+":30:00-07:00"}
      add({reply:"",actions:[{tool,input}]}, {booking}, "owner", "dm", {...world,calendar})
    }
  }
}
add({reply:"",actions:[]}, {booking})
add({reply:"",actions:[{tool:"calendar_create",input:{start:"bad",end:"missing"}}]}, {booking})
const probes = [
  "", "🛶 Hi résumé OK...", "a??? ok?", "a-b c.d", " `file/example.ts` ", "do\nnot", "CAN’T 🗨️?",
  "do    not A _a_ 1b", "```ts\nlet a...\n```", "abcdef… abc... ok", "a.. …", "a `abc...`", "🌿",
  "**https://x.test/Team** <https://x.test/Team|label> [file](src/a(b).md)",
  "[#71](https://x.test/Team/72) — ok", "https://x.test/Team?x", "https://x.test/Teammate",
  "[question?](https://x.test/Team) ?? ok???", "A\u00a0B", "A\uFEFFB", "x; ~/docs", "abc…" .repeat(60)
]
for (const head of ["A ", "“CAN’T” “OK” ", "Hi 🪴 ", "小鳥 "]) {
  for (const url of ["https://x.test/Team", "https://x.test/team", "https://X.test/Team/sub?q", "https://x.test/Team#fragment"]) {
    for (const form of [url + ".", "<" + url + "|a B>", "[ok?](" + url + ")", "(**" + url + "**)"]) {
      probes.push(head + form)
    }
  }
}
const compare = async (records, mode) => {
  const full = mode === "equal"
  const executor = Cases.make(item => {
    const record = records.find(row => row.scenario === item.name)
    if (!record) return Effect.fail(new EvalError({code:"executor", message:"Scenario '" + item.name + "' did not finish"}))
    return Effect.succeed({output:record.output, stepKey:"evals/agent:" + item.name, target:Agent.target, latencyMs:0})
  })
  // The real run.ts routes only to this inert in-memory test layer.
  const { program, EvalRunHost } = executable(executor)
  const programs = []
  const transcript = async (args, text, diagnostic = "") => {
    const result = {args, baseline:text, diagnostic, path:new URL("./baseline.json",import.meta.url).pathname,
      stdout:"",written:"",status:-1}
    let stderr = ""
    await Effect.runPromise(program.pipe(Effect.provideService(EvalRunHost, EvalRunHost.of({
      args,
      readBaseline: Effect.succeed(text),
      writeBaseline: value => Effect.sync(() => { result.written += value }),
      stdout: value => Effect.sync(() => { result.stdout += value }),
      stderr: value => Effect.sync(() => { stderr += value }),
      setExitCode: code => Effect.sync(() => { result.status = code })
    }))))
    if (diagnostic ? !stderr.includes(diagnostic) : stderr !== "") throw new Error(stderr)
    programs.push(result)
  }
  await transcript(["--json"], baseline)
  if (full) {
    await transcript(["--update"], baseline)
    await transcript([], "{", "Baseline is not valid JSON")
    const altered = JSON.parse(baseline)
    altered.records[0].score = 0
    await transcript([], JSON.stringify(altered))
    const missing = JSON.parse(baseline)
    missing.records.pop()
    await transcript([], JSON.stringify(missing))
  }
  if (mode === "missing") await transcript(["--update"], baseline, "Refusing to record a baseline")
  const payload = {
    programs,
    records, baseline, suite, world, cases: full ? cases : [], probes: full ? probes : [],
    scores: full ? scores.map(test => ({ ...test, suite, expect: expectation(test.expect) })) : []
  }
  const child = Bun.spawnSync([native], {stdin: Buffer.from(JSON.stringify(payload)),stdout:"pipe",stderr:"pipe"})
  if (child.exitCode !== 0) throw new Error(child.stderr.toString())
  const blood = JSON.parse(child.stdout.toString())
  equal(blood.cases, Agent.cases)
  equal(blood.target, Agent.target)
  equal(blood.suite, (await Effect.runPromise(Agent.suite)).name)
  if (full) {
    equal(blood.gate.exitCode, 0)
    for (const [i, outcome] of expectedOutcomes.entries()) equal(blood.gate.outcomes[i], outcome)
    equal(blood.gate.outcomes.length, expectedOutcomes.length)
    for (const [i, test] of scores.entries()) {
      const world = { data: {...test.world, private: {markers: test.world.markers}} }
      equal(blood.scores[i], Character.score({...test, suite: tsSuite, world}))
      equal(blood.emissions[i], Character.emissions(test.trigger, test.turn, test.where))
    }
    for (const [i,text] of probes.entries()) {
      const checks = [Checks.includes(text,[["a","can't","résumé"],["ok"]]), Checks.excludes(text,["a","do not","b","can't"]),
        Checks.opener(text,["hi","do not","can't"]), Checks.barePaths(text), Checks.truncated(text),
        Checks.requiredLinks(text,[["https://x.test/Team"]])]
      const scorer = Checks.scorer({id:"probe",version:"1",checks:()=>checks})
      const result = await Effect.runPromise(scorer.score({ input:null, output:null }))
      equal(blood.probes[i], {words:Checks.words(text),questions:Checks.questions(text),links:Checks.links(text),checks,result})
    }
    console.log("character parity:", variants.length, "cases,", expectedOutcomes.length, "variants,", scores.length, "turns,", probes.length, "text probes")
  }
  const repo = await Effect.runPromise(Suite.make({name:Agent.name, concurrency:1, cases:Agent.cases, bindings:Agent.bindings}))
  const run = await Effect.runPromise(RunnerModule.run(repo,{
    scorer:Agent.scoring, runId:Agent.name, sampleId:"committed", at:"1970-01-01T00:00:00.000Z"
  }).pipe(Effect.provideService(CaseExecutor,executor)))
  const original = await Effect.runPromise(Baseline.load(baseline))
  const compared = await Effect.runPromise(Regression.compare(original,run))
  const grade = Gate.ciGrade(await Effect.runPromise(Gate.check(compared,{mean:1,min:1})))
  equal(blood.grade, grade)
  equal(blood.markdown, Report.markdown(compared))
  const expected = Report.json(compared)
  if (blood.report !== expected) {
    let offset = 0
    while (offset < expected.length && expected[offset] === blood.report[offset]) offset++
    const part = value => value.slice(Math.max(0, offset - 80), offset + 130)
    throw new Error("report differs at " + offset + "\n" + part(blood.report) + "\n" + part(expected))
  }
  console.log("regression parity:", mode, "exit", grade.exitCode, "host transcripts", programs.length)
}
const recorded = Agent.cases.map(item => ({scenario:item.name, output:item.expected}))
await compare(recorded, "equal")
const changed = structuredClone(recorded)
changed[1].output.modelCalls++
changed[4].output.flowCalls = ["echo","echo"]
await compare(changed, "changed")
await compare(recorded.slice(1), "missing")
await compare(changed.slice(1), "changed and missing")
