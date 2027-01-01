// Oracle runs only the pinned pure implementations and seven reviewed
// static fixture modules. Router source files are read as inert text.
import assert from "node:assert/strict"
import { readFileSync, readdirSync } from "node:fs"
import { resolve } from "node:path"
import { Effect, FileSystem, Option, Path } from "effect"
import * as Discovery from "@smthrs/registry/Discovery"
import { virtualFileSystem, type Node } from "./registry/test/support/VirtualFileSystem.ts"
import * as Command from "./fs/src/Command.vibe"
import * as CommandTree from "./fs/src/CommandTree.vibe"
import * as Directive from "./fs/src/Directive.ts"
import * as FileRouter from "./fs/src/FileRouter.vibe"
import * as FlowInvoker from "./fs/src/FlowInvoker.vibe"
import * as Incur from "./fs/src/Incur.vibe"
import * as CommandLine from "./fs/src/internal/CommandLine.vibe"

const root = "/flows"
const files: Array<{ path: string; contents: string }> = []
const nodes = new Map<string, Node>()
function walk(directory: string, path: string) {
  const entries = readdirSync(directory, { withFileTypes: true })
  nodes.set(path, { kind: "directory", entries: entries.map((entry) => entry.name) })
  for (const entry of entries) {
    const item = resolve(directory, entry.name)
    const child = path + "/" + entry.name
    if (entry.isDirectory()) walk(item, child)
    else {
      assert(entry.isFile())
      const contents = readFileSync(item, "utf8")
      files.push({ path: child, contents })
      nodes.set(child, { kind: "file", contents })
    }
  }
}
walk(resolve("fs/test/fixtures/router/flows"), root)
const fs = virtualFileSystem(nodes)
const path = await Effect.runPromise(Effect.service(Path.Path).pipe(Effect.provide(Path.layer)))
const discovered = await Effect.runPromise(Discovery.make(fs, path).scan({ source: "flows", root, naming: "path", confinementRoot: root }))
const scan = await Effect.runPromise(FileRouter.scan({ root }).pipe(
  Effect.provideService(FileSystem.FileSystem, fs), Effect.provide(Path.layer)
))
assert.equal(scan.routes.length, 7)
const native = (route) => ({
  ...route,
  description: Option.getOrNull(route.description),
  ui: Option.getOrNull(route.ui),
  placement: Option.getOrNull(route.placement)
})
const scanned = scan.routes.map(native)
const route = (name: string, file = "scalar/number", extra = {}) => {
  const sourcePath = resolve("fs/test/fixtures/" + file + ".ts")
  return {
    ...scan.routes[0],
    name, segments: name.split("/"), sourcePath,
    description: Option.some(name + " description"),
    input: { _tag: "Module", path: sourcePath, field: "input" },
    output: { _tag: "Module", path: sourcePath, field: "output" },
    ...extra,
  }
}
const routes = [
  route("nested/visible", "command/visible"), route("deploy", "command/deploy"),
  route("number"), route("number/text", "scalar/number-to-number-text"),
  route("text/number", "scalar/number-text-to-number"), route("switch", "scalar/boolean"),
  route("void", "scalar/void"), route("hidden", undefined, { modelInvocable: false }),
  route("docs", undefined, { kind: "markdown" }), route("skills/demo", undefined, { kind: "skill" }),
  ...["a/b/c", "a!", "a", "😀", "\ue000", "café", "a\\b"].map((name) => route(name)),
]
const invalid = [
  [route("x"), route("x", undefined, { modelInvocable: false })],
  [route("café"), route("cafe\u0301")],
  [route("hidden", undefined, { modelInvocable: false, capabilities: [""] })],
  [route("bad", undefined, { segments: ["not", "bad"] })],
  [route("x", undefined, { sourcePath: "relative" })],
  [route("x", undefined, { description: Option.some("") })],
  [route("x", undefined, { input: { _tag: "Module", path: "", field: "input" } })],
  ...["a/../b", "a/./b", "a//b", "", "x\0y", "🍵".repeat(128), "x/".repeat(64) + "a"].map((name) => [route(name)]),
]
const tree = await Effect.runPromise(CommandTree.make(routes))
const surface = await Effect.runPromise(Command.make(routes))
const invoker = FlowInvoker.make({
  invoke: ({ flow, input }) => Effect.succeed(
    flow.name === "visible" || flow.name === "deploy"
      ? { accepted: true, number: input.number ?? 0 } : input
  ),
})
const lines = [
  "", "  ", "nested/visible --enabled prod", "quote 'a\\b' \"x y\"", "a --no-force -- --typo",
  "review --title='fix bug' --number=4821 --tag one --tag=two --no-draft -- --literal value\\ with\\ spaces",
  "bad 'unterminated", "tail\\", "a\0b", "x --bad.name=x", "x --prototype", "x --constructor=secret",
  "x --__proto__", "x --=x", "\ufeffx\u2003--name=🐾", "x \"\" ''", "漢".repeat(16385), "𐐀".repeat(8192),
  "x ".repeat(4097), "x".repeat(65537),
]
const lookups = [
  [], ["a/b"], ["a", "b"], ["a", "b", "c"], ["cafe\u0301", "cafe\u0301"], ["a", ""],
  ["a", "missing", "\0"], ["a", "b", "c", "🦊"], ["a\\b"], ["missing"], [""], ["x".repeat(4097)],
  ["a", "x".repeat(4097)], ["a", "x".repeat(16385)], Array(4097).fill("a"),
]
const commands = [
  ...["01", " 5", "1.", ".5", "+1", "-0", "1e-6", "1e309", "0x10", "0O11", "0b101", "0x20000000000001", "0x20000000000003", "1_000", "Infinity", "", "\ufeff3\u00a0"].map(text => "text/number '" + text + "'"),
  "unknown", "hidden", "docs", "skills/demo", "number 1", "number/text 1", "text/number 42", "switch --input",
  "switch --input=false", "switch false", "switch --input extra", "number/text 1 --typo x", "number 1 2",
  "number/text 1 --input 2", "deploy --force prod", "deploy --no-force prod -- --tag", "deploy --force",
  "nested/visible --number=42 --tags a --tags b --enabled", "nested visible --number 3 --tags '[\"x\",\"y\"]'",
  "nested visible --number 4 --tags x", "nested/visible --number TOP-SECRET", "nested visible --number=7 --unknown",
  "nested/visible --number 1 --number 2", "number --input=false", "number --input 42", "number --input 4.25",
]
const calls = [
  { name: "void" }, { name: "number" }, { name: "number", value: 2 }, { name: "number/text", value: 3 },
  { name: "text/number", value: "42" }, { name: "text/number", value: 42 }, { name: "hidden", value: 1 },
  { name: "nested/visible", value: { number: 9 } }, { name: "nested/visible/typo", value: { number: 1 } },
  { name: "switch", value: false }, { name: "switch", value: "false" },
]
let seed = 211
const pick = <T>(items: T[]) => items[(seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) % items.length]
for (let i = 0; i < 192; i++) {
  const pieces = ["a", "'b c'", "😀", "--force", "--", "雪", "--tag=x", "--no-flag", "''", "--x-y", "a\\ b", "--bad.name"]
  lines.push(Array.from({ length: i % 11 + 1 }, () => pick(pieces)).join(pick([" ", "\t", "\u00a0"])))
  const tokens = pick(routes).segments
  lookups.push([...tokens.slice(0, i % 4 + 1), pick(["", "missing", "b", "text", "--flag", "雪"])])
  if (i < 64) {
    commands.push("nested/visible --number=" + i + pick(["", " --enabled", " --no-enabled", " --tags one --tags two", " extra", " --tags=雪"]))
    calls.push({ name: pick(["number", "number/text", "text/number"]), value: i % 4 === 0 ? String(i) : i })
  }
}

const group = routes.slice(0, 4)
const runs = [
  ["number", "self", "--input", "42"], ["number/text", "--input", "5"],
  ["nested/visible", "--number", "7"], ["nested", "visible", "--number", "8"],
]
const payload = {
  group: group.map(native), runs,
  files, discovery: discovered, routes: routes.map(native), invalid: invalid.map(set => set.map(native)),
  lines, lookups, commands, calls,
}
const child = Bun.spawnSync([process.argv[2]], { stdin: Buffer.from(JSON.stringify(payload)), stdout: "pipe", stderr: "pipe" })
assert.equal(child.exitCode, 0, child.stderr.toString())
const actual = JSON.parse(child.stdout.toString())
const wire = (v) => JSON.parse(JSON.stringify(v ?? null))
const run = async (effect, project = (value) => value) => {
  const result = await Effect.runPromise(Effect.result(effect.pipe(Effect.provideService(FlowInvoker.FlowInvoker, invoker))))
  if (result._tag === "Success") return wire(project(result.success))
  const { code, method, description, path } = result.failure
  assert(code && method)
  return wire({ code, method, description, path })
}
assert.deepEqual(actual.scan, wire({ routes: scanned, warnings: scan.warnings }))
assert.deepEqual(actual.measured, wire(scanned))
assert.deepEqual(actual.directives, wire(["client", "local", "sandbox", "remote"].map(Directive.compile)))
assert.deepEqual(actual.order, CommandTree.traverse(tree).map(route => route.name))
assert.deepEqual(actual.listed, wire(surface.list()))
const compare = async (key, cases, project) => {
  assert.equal(actual[key].length, cases.length)
  for (const [i, item] of cases.entries()) {
    const expected = await project(item)
    try { assert.deepEqual(actual[key][i], expected) } catch (error) {
      console.error("Case", key, i, JSON.stringify(item).slice(0, 120))
      throw error
    }
  }
}
await compare("invalid", invalid, set => run(CommandTree.make(set), () => true))
await compare("lines", lines, text => run(Effect.gen(function*() {
  const argv = yield* CommandLine.lex(text)
  return [argv, CommandLine.splitName(argv), yield* CommandLine.parseFlags(argv, new Set(["force", "enabled"]))]
})))
await compare("lookups", lookups, argv => run(CommandTree.resolve(tree, argv), ({route, rest}) => [route.name, rest]))
await compare("commands", commands, text => run(surface.parse(text), ({route, argv, input}) => [route.name, argv, input]))
await compare("executed", commands, text => run(surface.execute(text)))
await compare("calls", calls, ({name, value}) => run(surface.call(name, value)))
// The fetch method below is Incur's local request handler. No listener,
// HTTP client, environment access, or terminal effects are involved.
const cli = await Effect.runPromise(Incur.createCli("flows", group).pipe(
  Effect.provideService(FlowInvoker.FlowInvoker, invoker),
  Effect.provideService(Incur.Host, { argv: () => [], env: () => undefined, stdout: () => {}, exit: () => {} })
))
try {
  const spec = await (await cli.fetch(new Request("http://localhost/openapi.json"))).json()
  assert.deepEqual(actual.paths, Object.keys(spec.paths).sort())
  await compare("runs", runs, async argv => {
    const writes = []
    await cli.serve([...argv, "--format", "json"], {
      stdout: text => writes.push(text), exit: code => assert.equal(code, 0),
    })
    return JSON.parse(writes.join(""))
  })
} finally {
  await cli.close()
}
console.log(JSON.stringify({ paths: actual.paths.length, runs: runs.length, routes: scanned.length, warnings: scan.warnings.length, directives: 4,
  order: actual.order.length, listed: actual.listed.length, invalid: invalid.length, lines: lines.length,
  lookups: lookups.length, commands: commands.length, executed: commands.length, calls: calls.length }))
