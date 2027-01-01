// Offline differential for Smithers ef605cd073b22db0fbc68ac7dff7d3cc7aedf911.
// Only the pinned pure functions and their original in-memory fixtures run.
// Emit a temporary Blood test on stdout, or pass --jsonl for a CLI corpus.
import { deepStrictEqual } from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const root = process.argv[2]
if (!root) throw Error("Expected path to the pinned Smithers tree")
function pinned(path: string, hash: string, start: string, end?: string) {
  const text = readFileSync(resolve(root, "packages", path), "utf8")
  const a = text.indexOf(start)
  const b = end ? text.indexOf(end, a) : text.length
  if (createHash("sha256").update(text).digest("hex") !== hash || a < 0 || b <= a) {
    throw Error("Unexpected reference " + path)
  }
  return text.slice(a, b)
}

const analysis = "smithers/build/targets/src/internal/analysis/"
const paths = pinned(analysis + "Paths.ts", "b4c9de1752d54cf255445aaf8ac957d446ff65b964789b3c59b641cc66773666",
  "export const matchesPattern =", "\n/**")
const graph = pinned(analysis + "Graph.ts", "791607d4988323c5995261256bcc882c7e560dbb16160bbdbf09edecad71eeb7",
  "export const expandGlobBraces =", "// A project can")
const checks = pinned("ci/src/predictive/WorkspaceChecks.ts", "998a168127ca94364f7a638c03d403a5a156758155f4357f5d866209951b7dcf",
  "export type WorkspaceCheckSelection")
const suite = pinned("ci/test/predictive/WorkspaceChecks.test.ts", "165dc8624673eb3ee086ca44aefba0c0b9fe3639ac76bf7ba3bf83444f416cc2",
  "const manifest =")
const source = [paths, graph, checks, `
export function runSuite(selectWorkspaceChecks, selectCheckFiles, describe, it, expect) {
${suite}
return snapshot
}
`].join("\n")
const js = new Bun.Transpiler({ loader: "ts" }).transformSync(source)
const ref = await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"))

type Inputs = { changed: string[], exclude?: string[] }
type Work = Inputs & { files: Map<string, string>, script: string }
type Files = Inputs & { files: Set<string> | Map<string, string>, include: string[], invalidate: string[] }
const packages: object[] = []
const files: object[] = []
function record(mode: "packages" | "files", input: object, expected: object) {
  if (process.argv[3] === "--jsonl") console.log(JSON.stringify({ mode, input, expected }))
  const target = mode === "packages" ? packages : files
  target.push({ ...input, expected: JSON.stringify(expected) })
  return expected
}
function workspace(input: Work) {
  return record("packages", { exclude: [], ...input, files: Object.fromEntries(input.files) },
    ref.selectWorkspaceChecks(input))
}
function file(input: Files) {
  return record("files", { exclude: [], ...input, files: Array.from(input.files.keys()) }, ref.selectCheckFiles(input))
}

// Execute the original assertions too. Both selectors observe every invocation.
const run = (_: string, body: () => void) => body()
const it = Object.assign(run, {
  each: (items: string[]) => (_: string, body: (item: string) => void) => items.forEach(body)
})
const snapshot: () => Map<string, string> = ref.runSuite(workspace, file, run, it, (got: unknown) => ({
  toEqual: (expected: unknown) => deepStrictEqual(got, expected)
}))
const upstream = packages.length + files.length

for (const suffix of [
  "", ".", "..", "/", "path//x", "a/.", "thing/", "../src", "A:a", "x\\y", "a\0b", "config.ts",
  "package.json", "pnpm-lock.yaml", "bun.lockb", ".yarnrc", "turbo.jsonc", "YARN.LOCK", "BUN.LOCK",
  "tsconfig..json", "tsconfig...json", "TSConfig.web.JSON", "JsConfig.foo.bar.json",
  "tsconfig.\n.json", "tsconfig.\u2028.json", "jsconfİg.json", "jsconfig.json\n", "file.md"
]) {
  for (const path of [suffix, "packages/app/" + suffix]) {
    const changed = ["packages/desktop/a.ts", path]
    const options = { changed, exclude: [path] }
    workspace({ ...options, files: snapshot(), script: "typecheck" })
    file({ ...options, files: new Set(changed), include: ["**/*.ts"], invalidate: ["rules/**"] })
  }
}
for (const spec of ["*", "workspace:*", "workspace:~", "workspace:^1", "link:pkg", "file:a", "portal:a",
  "../x", "workspace:a@1", "workspace:../p", "workspace:foo\n@1", "", 1, false, null, []]) {
  for (const key of ["dependencies", "optionalDependencies", "devDependencies", "peerDependencies"]) {
    const manifests = snapshot()
    manifests.set("packages/desktop/package.json", JSON.stringify({
      name: "desktop", [key]: { app: spec }, scripts: { typecheck: "tsc" }
    }))
    workspace({ files: manifests, changed: ["packages/app/src/x.ts"], script: "typecheck" })
  }
}
for (const name of ["@Lib/a", "A", "@a/b", "a_1.2-3", "1", "", "a/", "@a/", "b/a", "@a/a/a", "@-a/b",
  ".ignored", "a\n", "a b", "a+", "雪", "--all", "app", "constructor", "__proto__", null]) {
  const manifests = snapshot()
  manifests.set("packages/desktop/package.json", JSON.stringify({ name, scripts: { typecheck: "" } }))
  workspace({ files: manifests, changed: ["packages/desktop/src/x.ts"], script: "typecheck" })
}

// Generated dependency graphs include scriptless nodes, cycles, unrelated
// islands, repeated changes and all four dependency fields.
let state = 0x38c1
function pick(n: number) {
  state = (Math.imul(state, 1664525) + 1013904223) >>> 0
  return (state >>> 8) % n
}
for (let sample = 0; sample < 64; sample++) {
  const manifests = new Map([["package.json", '{"workspaces":["p/*"]}']])
  for (let i = 0; i < 9; i++) {
    const key = ["dependencies", "devDependencies", "optionalDependencies", "peerDependencies"][pick(4)]
    manifests.set(`p/${i}/package.json`, JSON.stringify({
      name: "pkg" + i, [key]: { ["pkg" + pick(9)]: "workspace:*" },
      scripts: pick(4) === 0 ? {} : { typecheck: "check" }
    }))
  }
  const changed = [`p/${pick(9)}/removed.ts`, `p/${pick(9)}/moved.ts`]
  workspace({ files: manifests, changed: [...changed, changed[0]], script: "typecheck" })
}
for (const include of [["**/*.{js,ts}"], ["**"], ["{a,b}.js"], [], ["*/**/*.ts"]]) {
  const keys = ["-a.js", 'a".js', "a\nb.js", "🩸.js", "\ue000.js", "a.js", "x.test.ts"]
  file({ files: new Set(keys), changed: keys.concat(keys), include, invalidate: [] })
}
if (process.argv[3] === "--jsonl") process.exit(0)

const patterns = new Set(["", "*", "**", "**/**", "src/**", "**/x", "x/**/**", "a**b", "**/*.{js,ts}",
  "{a,b}/**/{x,y}", "a{b,c", "{{a,b},c}", "{,}", "?", "[a-z]", "{*,x}{*,y}/z", "{**/,}a", "{a,b/}*"])
const parts = ["a", "b", "x", "*", "**", "/", "/*", "{,a}", "{a,b}", "{*,x}", "{**,a/}", "{/,*}", "{x,y}"]
for (let i = 0; i < 300; i++) patterns.add(Array.from({ length: 5 }, () => parts[pick(parts.length)]).join(""))
const candidates = ["", ".", "x", "a", "b", "a/b", "a/x", "b/y", "a/b/x", "b/a/z", "a/a/x", "a/b/y",
  "x/y/z", "src", "src/a.ts", "a.js", "a.ts", "a{b,c", "{a,c}", "*", "**", "/", "//", "a/", "a//b", "/a",
  "x/a", "?", "[a-z]", "💧", "雪.ts", "a\nb.js", "aaaaa", "abab", "x/x/x/x/x"]
const globs = [...patterns].map(pattern => ({
  pattern, bits: candidates.map(path => ref.matchesGlob(pattern, path) ? "1" : "0").join("")
}))
console.error(`${upstream} upstream invocations included in ${packages.length} package and ${files.length} file cases. ${globs.length * candidates.length} glob comparisons.`)

console.log(`namespace ci.predictive;
@derive(std.Json)
priv struct OraclePackage {
    files: Map<str, str>, changed: Vec<str>, script: str, exclude: Vec<str>, expected: str,
}
@derive(std.Json)
priv struct OracleFile {
    files: Vec<str>, changed: Vec<str>, include: Vec<str>, invalidate: Vec<str>, exclude: Vec<str>, expected: str,
}
@derive(std.Json)
priv struct OracleGlob { pattern: str, bits: str }
`)
function emit(name: string, rows: object[], body: string) {
  for (let i = 0; i < rows.length; i += 32) {
    console.log(`test "pinned ${name} from ${i}" {
    let rows = std.json.decode<Vec<Oracle${name}>>(r###"${JSON.stringify(rows.slice(i, i + 32))}"###)?
    for row in rows { ${body} }
}`)
  }
}
emit("Package", packages, "assert workspace_check_json(select_workspace_checks(row.files, row.changed, row.script, row.exclude)) == row.expected")
emit("File", files, `
        let live = Set.new<str>()
        for path in row.files { let _ = live.insert(path.clone()) }
        assert check_files_json(select_check_files(live, row.changed, row.include, row.invalidate, row.exclude)) == row.expected`)
emit("Glob", globs, `
        let paths: Vec<str> = std.json.decode<Vec<str>>(r###"${JSON.stringify(candidates)}"###)?
        for i in 0..paths.len() { assert targets.matches_glob(row.pattern, paths[i]) == (row.bits.byte(i) == '1') }`)
