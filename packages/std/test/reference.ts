// Offline oracle over the pinned implementations. Each tool sees only the
// generated in-memory tree. No system ripgrep or live workspace is used.
import { Context, Effect, FileSystem, Path, PlatformError } from "effect"
import * as Read from "@smthrs/std/Read"
import * as Ls from "@smthrs/std/Ls"
import * as Glob from "@smthrs/std/Glob"
import * as Grep from "@smthrs/std/Grep"
import * as Search from "@smthrs/std/Search"
import * as Portable from "@smthrs/std/PortableSearch"
import * as Conformance from "@smthrs/std/SearchConformance"
import * as Contract from "@smthrs/std/SearchContract"
import * as Ignore from "./packages/smithers/agent/std/src/internal/Ignore.ts"
import { createHash } from "node:crypto"

const rows = process.argv.includes("--rows")
const declarations = [Read, Ls, Glob, Grep].map(
  ({ name, description, capabilities, effects, activity, presentation }) => ({
    name,
    description,
    capabilities,
    effects,
    activity,
    presentation,
  }),
)
emit("declarations", [
  declarations,
  Read.effectsFor({ path: "a" }),
  Ls.effectsFor({ path: "src" }),
  Glob.effectsFor({}),
  Grep.effectsFor({ root: "src///" }),
  Grep.effectsFor({ root: "/" }),
])
function emit(label: string, data: unknown) {
  const json = JSON.stringify(data)
  if (json === undefined) throw Error(label)
  if (rows) console.log(label, json)
  console.log(label, createHash("sha256").update(json).digest("hex"))
}
const bytes = (text: string) => new TextEncoder().encode(text)
const entries = [
  ["repo/README.md", "\uFEFF# Welcome\r\nOne\nTwo\r\nlast"],
  ["repo/src/alpha.ts", "export function expand() {\n  let Needle = 1\n  extra\n  needle\n  near\n  needle\n}\n"],
  ["repo/src/z.py", "def line():\n    needle?\n    tail\n\nprint(1)\n"],
  ["repo/src/nested/a.txt", "x\rneedle\nfoo\nfoo\nneedle\r\n"],
  ["repo/.gitignore", "*.tmp\n!keep.tmp\n/vendor\n"],
  ["repo/.secret", "needle\n"],
  ["repo/keep.tmp", "needle\n"],
  ["repo/other.tmp", "needle\n"],
  ["repo/.git/entry", "needle\n"],
  ["repo/vendor/e.ts", "needle\n"],
  ["repo/node_modules/x.ts", "needle\n"],
  ["repo/\uE000", ""],
  ["repo/🦊", "a+b\n"],
  ["repo/mixed.bin", "needle\n\0invalid"],
  ["repo/empty", ""],
  ["repo/long", "🐍".repeat(2002) + "\n"],
  ["repo/big", ("z".repeat(1999) + "\n").repeat(31)],
] as const
const fixture = new Map(entries.map(([file, text]) => [file, bytes(text)] as const)) as Map<string, Uint8Array>
fixture.set("repo/bad", new Uint8Array([0xff, 0x80]))
function fsOf(files: Map<string, Uint8Array>, path: Path.Path) {
  const dirs = new Map<string, string[]>([[".", []]])
  const missing = (file: string) =>
    PlatformError.systemError({ _tag: "NotFound", module: "FileSystem", method: "stat", pathOrDescriptor: file })
  for (const file of files.keys()) {
    let parent = "."
    const segments = file.split("/")
    for (let i = 0; i < segments.length; i++) {
      const children = dirs.get(parent)!
      if (!children.includes(segments[i]!)) children.push(segments[i]!)
      parent = path.join(parent, segments[i]!)
      if (i + 1 < segments.length && !dirs.has(parent)) dirs.set(parent, [])
    }
  }
  return FileSystem.makeNoop({
    stat: (file) => {
      const key = path.normalize(file)
      return files.has(key) || dirs.has(key)
        ? Effect.succeed({
            type: dirs.has(key) ? "Directory" : "File",
            size: BigInt(files.get(key)?.length ?? 0),
          } as FileSystem.File.Info)
        : Effect.fail(missing(file))
    },
    readLink: (file) => Effect.fail(missing(file)),
    readDirectory: (file) =>
      dirs.has(path.normalize(file))
        ? Effect.succeed(dirs.get(path.normalize(file))!)
        : Effect.fail(missing(file)),
    readFile: (file) =>
      files.has(path.normalize(file))
        ? Effect.succeed(files.get(path.normalize(file))!)
        : Effect.fail(missing(file)),
    readFileString: (file) =>
      files.has(path.normalize(file))
        ? Effect.succeed(new TextDecoder().decode(files.get(path.normalize(file))))
        : Effect.fail(missing(file)),
  })
}
const program = Effect.gen(function* () {
  const path = yield* Path.Path
  const bindings = (files: Map<string, Uint8Array>) => {
    const fs = fsOf(files, path)
    const base = Context.make(FileSystem.FileSystem, fs).pipe(Context.add(Path.Path, path))
    const portable = Portable.make(base)
    return { portable, services: Context.add(base, Search.Search, portable) }
  }
  const { services } = bindings(fixture)
  const call = <A>(
    action: Effect.Effect<
      A,
      { code: string; message: string; path?: string },
      FileSystem.FileSystem | Path.Path | Search.Search
    >,
  ) =>
    action.pipe(
      Effect.provide(services),
      Effect.match({
        onSuccess: (v) => v,
        onFailure: (e) => ({
          code: e.code,
          message: e.message,
          ...(e.path === undefined ? {} : { path: e.path }),
        }),
      }),
    )
  const readInputs: Read.Input[] = [
    { path: "repo/README.md" },
    { path: "repo/README.md", offset: 2, limit: 2 },
    { path: "repo/README.md", offset: 5 },
    { path: "repo/empty" },
    { path: "repo/empty", offset: 2 },
    { path: "repo/mixed.bin" },
    { path: "repo/bad" },
    { path: "repo/src" },
    { path: "repo/REA" },
    { path: "repo/long" },
    { path: "repo/big" },
  ]
  const lsInputs: Ls.Input[] = [
    { path: "repo" },
    { path: "repo", offset: 3, limit: 4 },
    { path: "repo/README.md" },
    { path: "gone" },
    { path: "repo/src", offset: 4 },
  ]
  emit("read", yield* Effect.forEach(readInputs, (q) => call(Read.run(q))))
  emit("ls", yield* Effect.forEach(lsInputs, (q) => call(Ls.run(q))))
  const globInputs: Glob.Input[] = [
    { pattern: "**/*" },
    { pattern: "**/*", hidden: true, noIgnore: true, limit: 3 },
    { pattern: "**/*.{ts,py}" },
    { pattern: "*.tmp" },
    { pattern: "/src/**", limit: 0 },
    { pattern: "missing/*.ts" },
    { pattern: "repo/src/*.ts" },
    { pattern: "node_modules/*.ts" },
    { pattern: ".hidden/x" },
    { pattern: "!src" },
    { pattern: "no", root: "repo/README.md" },
    { pattern: "x", root: "missing" },
  ]
  emit("glob", yield* Effect.forEach(globInputs, (q) => call(Glob.run({ root: "repo", ...q }))))
  const grepInputs: Grep.Input[] = [
    { pattern: "needle", context: 2, smartCase: true },
    { pattern: "needle", beforeContext: 2, afterContext: 1, maxCount: 1, limit: 2 },
    { pattern: "needle", filesWithMatches: true, noIgnore: true, hidden: true },
    { pattern: "needle", globs: ["**/*.ts", "!src/**", "src/alpha.ts"], limit: 1 },
    { pattern: "^needle$", context: 1, root: "repo/src/nested/a.txt" },
    { pattern: "a+b" },
    { pattern: "needle", root: "repo/mixed.bin" },
    { pattern: "needle", limit: 0 },
    { pattern: "n(e|E)+dle", ignoreCase: true, symbols: false },
    { pattern: "never", globs: ["missing/*.ts", "*.py"] },
    { pattern: "x", ignoreCase: true, smartCase: true },
    { pattern: "", context: 0, beforeContext: 1 },
    { pattern: "(", maxCount: 0 },
  ]
  emit("grep", yield* Effect.forEach(grepInputs, (q) => call(Grep.run({ root: "repo", ...q }))))
  for (const seed of [1, 2, 42, 2027, 1919810, 4294967295]) {
    const plan = Conformance.plan({ seed, root: "root", files: 8, calls: 15 })
    const { portable } = bindings(new Map(plan.files.map(({ path, content }) => ["root/" + path, bytes(content)])))
    emit("plan/" + seed, plan)
    emit("results/" + seed, [
      yield* Effect.forEach(plan.grep, (q) => portable.grep(q)),
      yield* Effect.forEach(plan.glob, (q) => portable.glob(q)),
    ])
  }
}).pipe(Effect.provide(Path.layer))
await Effect.runPromise(program)
const regex = [
  "",
  "hello",
  "\\w",
  "\\1",
  "a\\",
  "(?:a)",
  "(?!x)",
  "[[a]",
  "[[:digit:]]",
  "[a&&b]",
  "[a--z]",
  "[a~~b]",
  "[]",
  "[^]",
  "a{2000}",
  "a{3,2}",
  "^a$",
  "*",
  "{",
  "}",
  "(?:",
  "a**",
  "x??",
  "]",
  "[",
  "(",
  "((a)",
  "a)",
  "[z-a]",
  "a\\!",
  "\\-",
  "[^x]",
  "ab{2,}",
  "(?:x)*",
  "[a\\-z]",
  "🦊",
  "a\n",
  "(".repeat(129) + "a" + ")".repeat(129),
  "(abc){1000}{1000}",
  "(abcdefghij){1000}",
]
emit(
  "regex",
  regex.map((p) => Contract.validatePattern(p, false)?.message ?? null),
)

const matching = [
  "",
  "a",
  "^a$",
  "^$",
  "a|b",
  "(ab|bc)+",
  "(a*)*b",
  "(a|)*",
  "[^xyz]",
  "[a-z]+",
  "^[A-Z]+$",
  "[a-cA-C0-9_]+",
  "a{1,3}b",
  "(a?){0,3}b",
  "ab{2,}",
  "(abc|[ab])+$",
  "a+?",
  "a.*b",
  "(a|aa)*b",
  "^[\\^]$",
  "[$]",
  "^[^\\^]$",
  "a\\+b",
  "^.$",
  "^..$",
  "(?x)",
  "a\\",
  "a.b",
  "^k$",
  "^s$",
  "[K-S]",
  "^a.$",
  "^a[^x]$",
  "^a$|^$",
  "^a*?$",
  "(ab){0}",
  "(b|)a+$",
]
const candidates = [
  "",
  "a",
  "aa",
  "aaa",
  "aaaaab",
  "b",
  "abb",
  "aabb",
  "bc",
  "baba",
  "a+b",
  "abc",
  "c",
  "XYZ",
  "k",
  "S",
  "K",
  "ſ",
  "^",
  "$",
  "ñ",
  "🦊",
  "a🦊",
  "a\r",
  "a\n",
  "x\n",
  "ab\n",
  "a\u2028",
  "a\u2029",
]
let matchingBits = ""
for (const p of matching)
  for (const fixed of [false, true])
    for (const insensitive of [false, true]) {
      if (Contract.validatePattern(p, fixed)) continue
      const matcher = Contract.expression(p, fixed, insensitive)
      for (const value of candidates) matchingBits += matcher.test(value) ? "1" : "0"
    }
emit("matching", matchingBits)
const globCases = [
  "**/*",
  "*",
  "d/",
  "/a",
  "*.txt",
  "*.ts  ",
  "/d/**",
  "/d/./*.ts",
  "./a",
  "././d/**/*",
  "**/a",
  "**/?.ts",
  "**/??.ts",
  "**/????.ts",
  "**/*.{ts,js}",
  "{d,lib}/**/*",
  "d/{a,b}{.ts,.js}",
  "d//*",
  "a**b",
  "!*.ts",
  "!d/",
  "!!foo",
  "foo/**/bar",
  "foo/**",
  "{,a}b",
]
const paths = [
  "a",
  "b",
  "ab",
  "aaab",
  "foo/bar",
  "foo/a/bar",
  "x/foo/bar",
  "d/a.ts",
  "d/b.js",
  "d/é.ts",
  "lib/🦊.ts",
  "x/a",
  "d/a.txt",
  "!foo",
  "!a.ts",
  "!*.ts",
  "é.ts",
  "x/y/a",
]
const filters = [
  ["**/*", "!d/**", "d/a.ts"],
  ["!d"],
  ["!d/", "*.ts"],
  ["*.ts", "!d/"],
  ["!**/a", "!foo/**"],
  ["!*.ts", "!*.js"],
  ["!*.ts", "**/*"],
  [".//*"],
  [],
]
emit("globGrammar", [
  globCases.map((p) => [
    Contract.canonicalGlob(p),
    paths.map((path) => Contract.matchesGlob(p, path, path.split("/").at(-1)!)),
  ]),
  filters.map((f) => paths.map((path) => Contract.includedByGlobs(f, path, path.split("/").at(-1)!))),
])
const invalidGlobs = ["", "   ", "é", "a\nb", "[a]", "a\\b", "{a}", "a}", "{a,b", "{a,{b,c}}"]
emit(
  "globInvalid",
  invalidGlobs.flatMap((g) => [g, "!" + g]).map((p) => Contract.validateGlob(p)?.message ?? null),
)
const ignores = [
  "*.ts\n!a.ts",
  "/d/\n!d/b.js",
  "[]a].txt\nx*\n",
  "{foo,{lib,d}}/**",
  "\\!foo",
  "\\#issue",
  "*.{ts,js}",
  "[!d]*",
  "d/[a-z].ts",
  "a\\ \n",
  "foo/**/bar",
  "a{,}b",
  "a\\\nb\n}\n*.md",
  "#x\na  \n!a",
  "é.ts",
]
emit(
  "ignore",
  ignores.map((rule) => {
    const rules = [Ignore.parse("root", rule)]
    return [...paths, "x", "a.txt", "].txt", "a ", "#issue", "a.md"].map((path) =>
      Ignore.ignored(rules, "root/" + path, path.split("/").at(-1)!, false, (_, to) => to.slice(5)),
    )
  }),
)
