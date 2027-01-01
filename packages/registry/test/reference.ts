// Offline reference. The Smithers source and virtual test filesystem are
// extracted from the same pinned revision by reference.sh.
import { Effect, Path, FileSystem, Option } from "effect"
import * as ModuleFlow from "@smthrs/registry/ModuleFlow"
import * as Authority from "./packages/smithers/agent/registry/src/internal/Authority.ts"
import * as Pack from "@smthrs/registry/Pack"
import * as Registry from "@smthrs/registry/Registry"
import * as Disclosure from "@smthrs/registry/Disclosure"
import * as Descriptor from "@smthrs/registry/Descriptor"
import * as MarkdownFlow from "@smthrs/registry/MarkdownFlow"
import * as Discovery from "@smthrs/registry/Discovery"
import * as Digest from "@smthrs/core/Digest"
import { virtualFileSystem, type Node } from "./packages/smithers/agent/registry/test/support/VirtualFileSystem.ts"

const tree = new Map<string, Node>()
const examples: Array<[string, string, string?, string?]> = [
  ["/project/flow.mdx", "root"],
  [
    "/project/alpha/flow.mdx",
    "A & <one>",
    "name: old\nflows: [read, write]\ncapabilities: [read, read]\nmodel: [fast, smart]\nmetadata:\n  smithers.input.target: review\n",
    "Go [args.target]\n",
  ],
  ["/project/alpha/SKILL.md", "loses"],
  ["/project/hidden/SKILL.md", "hidden", "disable-model-invocation: true\ncapabilities: []\n"],
  ["/project/channels/a/flow.mdx", "skip"],
  ["/project/.ignore/a/flow.mdx", "skip"],
  ["/project/node_modules/a/flow.mdx", "skip"],
  [
    "/project/nested/x/flow.mdx",
    "nested",
    "capabilities: [fs:write:src/output]\nplacement: local\nbudget: {tokens: 200, usd: 0.4, onExceeded: park}\ndeadline: 30 seconds\neffects: {writes: [src/output], tier: sealed}\n",
  ],
  ["/other/alpha/flow.mdx", "other"],
  ["/other/beta/flow.mdx", "beta", "legacy: old\n"],
  ["/local/f/alpha/flow.mdx", "local alpha"],
  ["/local/f/z/flow.mdx", "z"],
  ["/local/s/z/SKILL.md", "again"],
  ["/installed/f/z/flow.mdx", "installed z"],
  ["/installed/f/third/flow.mdx", "third"],
  ["/skills/note/SKILL.md", "memo", "name: note\nallowed-tools: Read Glob\n"],
  ["/skills/note/flow.mdx", "ignored"],
]
const add = (path: string, contents: string) => {
  const parts = path.split("/")
  for (let i = 1; i < parts.length; i++) {
    const dir = parts.slice(0, i).join("/") || "/"
    const existing = tree.get(dir)
    if (existing && existing.kind !== "directory") throw Error("not a directory")
    const entries = existing?.entries ?? []
    const name = parts[i]!
    if (!entries.includes(name)) tree.set(dir, { kind: "directory", entries: [...entries, name] })
  }
  tree.set(path, { kind: "file", contents })
}
for (const [path, description, extra = "", body = "body"] of examples)
  add(path, "---\ndescription: " + description + "\n" + extra + "---\n" + body)
const local =
  '{"name":"kit","version":"1.0","flows":["f"],"skills":["s"],"requires":{"smithers":"^1.0"},"extra":1}'
add("/local/pack.json", local)
add("/installed/pack.json", '{"name":"bundle","version":"2","flows":["f"]}')
const measured = "/repo/.smithers/flows/a/flow.mdx"
add(measured, "---\ndescription: original\n---\noriginal")
for (const lock of ["pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lock", "bun.lockb"])
  add("/repo/" + lock, lock)
const cases: Array<[string, string]> = [
  ["ok", "description: >-\n  Helpers for\n  a task\nallowed-tools: Read Glob"],
  ["control", "description: test\nmetadata: {secret: [nested]}"],
  ["extra", "description: test\nvendor: [{inner: {__proto__: test}}]"],
  ["prototype", "description: test\nprototype: test"],
  ["nested", "description: test\nmetadata: {constructor: value}"],
  ["bad", "description: [bad YAML PRIVATE_TOKEN"],
  ["duplicate", "description: one\ndescription: two"],
  ["alias", "description: &label Hello\nmetadata: {label: *label}"],
  ["recursive", "description: test\nmetadata: &ref {value: *ref}"],
  ["mismatch", "description: test"],
  ["tools", "description: bad\nallowed-tools: [Read]"],
  ["bad--name", "description: test"],
]
for (const [name, fields] of cases) {
  add(
    "/cases/" + name + "/SKILL.md",
    "---\nname: " + (name === "mismatch" ? "other" : name) + "\n" + fields + "\n---\nBody",
  )
}
const fs = virtualFileSystem(tree)
const summarize = (descriptors: readonly Descriptor.FlowDescriptor[]) =>
  descriptors.map((d) => [d.name, Descriptor.declarationDigest(d), Descriptor.executionDigest(d)])
const emit = (value: unknown) => {
  const text = Digest.canonical(JSON.parse(JSON.stringify(value)))
  if (process.argv.includes("--rows")) console.log(text)
  console.log(Digest.digest(text))
}
const program = Effect.gen(function* () {
  const path = yield* Path.Path
  const discovery = Discovery.make(fs, path)
  const first = yield* Pack.read(fs, path, "/local")
  const installed = yield* Pack.read(fs, path, "/installed")
  const config = {
    sources: [
      { source: "project", root: "/project", naming: "path" },
      { source: "libraries", root: "/other", naming: "path" },
      {
        source: "project-skills",
        root: "/skills",
        naming: "frontmatter",
        skills: true,
        undeclaredCapabilities: "none",
      },
    ],
    packs: {
      installed: [
        { ...installed, origin: "installed" },
        { ...first, origin: "local" },
      ],
      runtimeVersion: "1.2.0",
    },
  } as const
  const registry = yield* Registry.make(config).pipe(Effect.provideService(Discovery.Discovery, discovery))
  const entries = yield* registry.list()
  emit(summarize(entries))
  emit(yield* registry.warnings())
  emit([Disclosure.toEntries(entries), Disclosure.toXml(entries)])
  emit([
    yield* registry.runPrompt("alpha", { args: "" }),
    yield* registry.runPrompt("alpha", { args: '{"target":"new"}' }),
    yield* registry.runPrompt("hidden", { args: "more" }),
  ])
  emit([
    first,
    Pack.digest(first.manifest, [
      { path: "z", contents: "2" },
      { path: "a", contents: "🦊" },
      { path: "a", contents: "0" },
    ]),
  ])

  const library = yield* discovery.scan({
    source: "project-skills",
    root: "/cases",
    naming: "frontmatter",
    skills: true,
    undeclaredCapabilities: "none",
  })
  emit([summarize(library.entries), library.warnings])
  const scoped = yield* Registry.make({ sources: Registry.projectSources(path, { root: "/repo" }) }).pipe(
    Effect.provideService(Discovery.Discovery, discovery),
  )
  const row = yield* scoped.get("a")
  const xmlRows = [
    { ...row, name: "\ue000", description: "<\"&>'\u0001\ufdd0\ufffe" },
    { ...row, name: "🦊", description: "🦊\u{10fffe}" },
    { ...row, name: "hidden", modelInvocable: false },
  ]
  emit([Disclosure.toEntries(xmlRows), Disclosure.toXml(xmlRows)])
  const pin = Descriptor.executionDigest(row)
  emit([summarize([row]), row.lockfiles, yield* scoped.loadBody("a", pin)])
  add(measured, "---\ndescription: edited\n---\nedited")
  const stale = yield* Effect.flip(scoped.loadBody("a", pin))
  yield* scoped.refresh()
  const changed = yield* Effect.flip(scoped.loadBody("a", pin))
  const missing = yield* Effect.flip(scoped.get("missing"))
  const input = yield* Effect.flip(registry.runPrompt("alpha", { args: '{"unexpected":"yes"}' }))
  emit([stale, changed, missing, input].map((e) => [e.code, e.module, e.method, e.path, e.message]))
}).pipe(Effect.provideService(FileSystem.FileSystem, fs), Effect.provide(Path.layer))
await Effect.runPromise(program)

const caps = [
  "Read",
  "glob",
  "LS",
  "grep",
  "net:get:host",
  "model:call",
  "jj:diff",
  "jj:status",
  "*",
  "fs:read",
  "net:post",
  "fs:write:",
  "fs:write:/root",
  "fs:write:src/../out",
  "fs:write:src/../../out",
  "fs:write:~/file",
  "fs:write:a//b",
  "fs:write:src/$HOME",
  "fs:write:src/%USER%",
  "fs:write:src/.",
  "fs:write:.",
  "fs:write:Z:/x",
  "fs:write:file:///x",
  "fs:write:reports/2027-01",
  "fs:write:../escape",
  "fs:write:..prefix",
]
emit(caps.flatMap((a) => caps.map((b) => Authority.inferEffectTier([a, b]))))
const limits = [
  "1",
  "1e3",
  "2s",
  "1.5 seconds",
  "1 milliseconds",
  "1 milli",
  "30 minutes",
  "1 hour",
  "1 day",
  "1 week",
  "1 month",
  "1000000 nanos",
  "1500 micros",
  "1_000",
  "1 sec",
  "1.5",
  "01",
  "3   seconds",
  "2 Seconds",
  " 2 seconds ",
  "0",
  "-1",
  "9007199254740992",
]
emit(limits.map(Descriptor.deadlineMillis))
const metadata = [
  "capabilities: []\nmodel: fast",
  "capabilities: [fs:read, fs:read]\neffects: {mode: expected, tier: irreversible}",
  "capabilities: [fs:write:../out]\neffects: {tier: sealed, onConflict: lane}",
  "capabilities: []\nsandbox: {provider: just-bash, network: {allow: [example.com]}, cpus: 0.5, memoryMib: 256}",
  "capabilities: []\nplacement: remote\nsandbox: {provider: container}",
  "capabilities: []\nbudget: {tokens: 2, extra: no}",
  "capabilities: []\ndisable-model-invocation: maybe",
  "capabilities: []\nmodel: []",
  "capabilities: [read]\nmetadata: {smithers.input.args: text}",
  "capabilities: [read]\nmetadata: {smithers.input.release: test}",
  "capabilities: []\neffects: {mode: unexpected, tier: raw}",
  "capabilities: [glob]\nflows: Read Glob\ndeadline: 0 seconds",
  "capabilities: []\nschema: ignored\nexperimental: yes",
  "capabilities: []\nmodel: [fast, smart]\nplacement: client",
]
const origin = new Descriptor.Provenance({ source: "x", root: "/x" })
const details = {
  path: "/x/a/flow.mdx",
  baseDirectory: "/x/a",
  naming: "path",
  name: Option.some("a"),
  dirBasename: "a",
  provenance: origin,
} as const
emit(
  metadata.map((extra) => {
    const row = MarkdownFlow.fromMarkdown({ ...details, text: "---\ndescription: test\n" + extra + "\n---\nbody" })
    return [summarize(Option.toArray(row.descriptor)), row.warnings]
  }),
)
const mod =
  'export default Flow.make("a", { description: "Review", capabilities: [], flows: [], body: () => undefined })'
const declared = ModuleFlow.fromModule({
  ...details,
  path: "/x/a/flow.ts",
  text: mod,
  imports: [{ path: "./helper.ts", contentDigest: Digest.digest("helper") }],
  hostImports: ["@smthrs/flow"],
})
const entry = Option.getOrThrow(declared.descriptor)
if (process.argv.includes("--rows")) console.log(JSON.stringify(entry))
// The pinned declarationDigest rejects the nested ModuleImport schema
// instance. Take that digest from a module with no local helpers instead.
const leaf = ModuleFlow.fromModule({ ...details, path: "/x/a/flow.ts", text: mod, hostImports: ["@smthrs/flow"] })
emit([Descriptor.executionDigest(entry), summarize([Option.getOrThrow(leaf.descriptor)])])
const plain = Option.getOrThrow(
  MarkdownFlow.fromMarkdown({
    ...details,
    text: "---\ndescription: hi\n---\nbody",
    provenance: new Descriptor.Provenance({ source: "sample", root: "/x" }),
  }).descriptor,
)
console.log(Descriptor.executionDigest(plain))
console.log(Descriptor.declarationDigest(plain))
