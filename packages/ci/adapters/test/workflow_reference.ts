// Independent, offline Smithers 766c75b6 oracle for the Blood test digests.
// Use the reviewed archive in ../README.md. Import no workspace or process host.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync, readdirSync } from "node:fs"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"
import { createRequire } from "node:module"

if (process.argv.length !== 3) throw Error("Expected one pristine Smithers reference archive")
const archive = resolve(process.argv[2])
const root = join(archive, "packages/ci/src")
const digest = createHash("sha256")
const inputs = ["adapters", "chain", "inventory"].flatMap(dir =>
  readdirSync(join(root, dir)).map(name => dir + "/" + name)).sort()
assert.equal(inputs.length, 27)
for (const name of inputs) {
  digest.update(name).update("\0").update(readFileSync(join(root, name))).update("\0")
}
assert.equal(digest.digest("hex"), "27a7460d351db0c23747dee2ff3c7917192f362f189cdb1661c2d49fee9736fc")
for (const [dependency, version] of [["yaml", "2.9.1"], ["effect", "4.1.1"]]) {
  const info = join(archive, "node_modules", dependency, "package.json")
  assert.equal(JSON.parse(readFileSync(info, "utf8")).version, version)
}
const from = (name: string) => import(pathToFileURL(join(root, name + ".ts")).href)
const { canonicalDigest } = await from("chain/index")
const { cellsOf } = await from("adapters/Matrix")
const { checksOf, isPosixShell } = await from("adapters/Workflows")
const { satisfiedBy, satisfies, versionIn } = await from("adapters/Toolchains")
const yaml = createRequire(join(root, "adapters/Workflows.ts"))("yaml")
const workflow = ".github/workflows/ci.yml"
const fixture = (file: string) => readFileSync(new URL("../src/" + file + "_tests.blood", import.meta.url), "utf8")
function body(file: string) {
  const written = fixture(file).match(/workflow_tree\(r#"([\s\S]+?)"#\)/)
  assert.ok(written, "Missing shared workflow in " + file)
  return new Map([[workflow, written[1]]])
}
function check(name: string, file: string, binding: string, results: unknown[], count: number) {
  assert.equal(results.length, count, name)
  const hash = canonicalDigest(results)
  const expected = "assert ci.chain.canonical_digest(" + binding + ")? == " + JSON.stringify(hash)
  assert.ok(fixture(file).split("\n").some(line => line.trim() === expected), name + " differs from Blood: " + hash)
  console.log(name, count, hash)
}

const axes = ["", "n: [1, 2],", "n: [1.0, '1', true, 'true'],", "n: [-0.0, false, 1e0],",
  "n: [a, A, ''],", "os: [a, b], n: [1, 1],", "n: [1], os: [a, b],",
  "'😀': [v, w], '\ue000': [u, t],"]
const includes = ["[]", "[{}]", "[{n: 1}]", "[{n: '1'}, {n: true}, {n: '1'}]",
  "[{color: x}, {n: 1, color: y}]", "[{os: b}, {n: 3}, {n: 3, os: z}]",
  "[{n: 0}, {n: a, y: 1}, {y: 2}]", "[{flag: false, os: a}, {flag: true}]",
  "[{n: -0.0}, {n: 1.0}]", "[{n: null}]"]
const excludes = ["[]", "[{}]", "[{n: 1}]", "[{n: true}]", "[{n: a}]", "[{n: '1'}]", "[{os: b, n: 1}]",
  "[{n: 1}, {n: 2}]", "[{x: a}]", "[{os: null}]"]
const cells = []
for (const axis of axes) for (const include of includes) for (const exclude of excludes) {
  const input = "strategy:\n  matrix: {" + axis + " include: " + include + ", exclude: " + exclude + "}\n"
  cells.push(cellsOf(yaml.parse(input).strategy))
}
check("Literal matrices", "observation_matrix", "cases", cells, 800)

const options = ["", "-e", "-eexu", "-x", "-U", "-o", "-eo", "-o pipefail", "-xeuo pipefail",
  "pipefail", "--norc", "--noprofile", "--", "-", "-c", "errexit", "o", "{0}"]
const decisions = []
for (const program of ["bash", "sh", "BASH", "/bin/bash"]) {
  for (const left of options) for (const right of options) for (const end of ["", "{0}", "'{0}'"]) {
    decisions.push(isPosixShell("\ufeff" + program + "\t" + left + "\u00a0" + right + "\u000b" + end + "\u2029"))
  }
}
check("Shell grammar", "observation_shell", "decisions", decisions, 3888)
const defaults = []
for (const name of ["bash", "sh -e {0}", "bash -eo pipefail {0}", "sh --norc {0}", "bash -c {0}", "pwsh",
  "D:\\cygwin\\bin\\bash.exe '{0}'"]) {
  const prefix = "on: push\njobs:\n  x:\n    runs-on: ubuntu-latest\n"
  const steps = "    steps:\n      - run: make\n"
  for (const text of [
    prefix + steps + "        shell: " + name + "\n",
    prefix + "    defaults:\n      run:\n        shell: " + name + "\n" + steps,
    "defaults:\n  run:\n    shell: " + name + "\n" + prefix + steps
  ]) defaults.push(checksOf(new Map([[workflow, text]])))
}
check("Shell defaults", "observation_shell", "traces", defaults, 21)

const manifest = (test: string) => JSON.stringify({ scripts: { test } })
const contexts: Record<string, string>[] = [
  {}, { "docs/package.json": manifest("vitest") }, { "package.json": manifest("node --test") },
  { "package.json": manifest("no test specified") },
  { [workflow]: "on: release\njobs: {publish: {runs-on: linux, steps: [{run: npm publish}]}}\n" },
  { [workflow]: "on: push\njobs: {test: {runs-on: linux, steps: [{run: go test}]}}\n" },
  { [workflow]: "jobs: [unclosed" }, { "package.json": "[unclosed" }
]
const manifests = ["Cargo.toml", "build.zig", "go.mod", "pyproject.toml"]
const hosts = [undefined, {}, { go: "1.22.0", python: "3.12.0" }, { rust: "1.80.0", zig: "0.13.0" }]
const implied = []
for (const context of contexts) for (let mask = 0; mask < 16; mask++) {
  for (const mode of [0, 1, 2]) for (const tools of hosts) {
    const tree = new Map(Object.entries(context))
    manifests.forEach((path, i) => {
      if (mask & (1 << i)) tree.set(path, i === 3 && mode === 1 ? "[tool.pytest.ini_options]" : "")
    })
    if (mode === 2) tree.set("tests/test.py", "blob:abc")
    implied.push(canonicalDigest(checksOf(tree, tools)))
  }
}
check("Root manifests", "observation_manifests", "cases", implied, 1536)

const actual = ["unknown", "0", "0.0.3", "0.0.4", "0.2.9", "1.26.0", "1.85.0-nightly", "3.11.2", "16.0",
  "18.1", "20.0", "v22.1.0", "24.22.2", "25.0.0", "26.0", "24.1.3.4"]
const specs = ["", "x", "*", "24", "v24", "24.22", "24.22.2", "24.1.3.4", "24.x", "24.X.x", "24.*",
  "24.x.1", "24.x.y", "24..2", "24.", "v", "latest", "nightly", "3.13t", "stable",
  "go1.26", "lts/*", "lts", "lts/krypton", "LTS/Jod", "lts/gallium", "lts/unknown",
  "^0.0.3", "^0.2.3", "^0", "^1.2", "^24", "~24", "~24.22", "~24.22.3", ">=20 <23",
  ">= 24", ">=\t21.1 <\t25", ">=x", ">x", "=24", ">24", ">24.22", ">24.22.1", "<=24",
  "<=24.22", "<=24.22.1", "<24", "20 || 24", " || 24", "1.2 - 2.3", "^", ">=", "v0.0.3",
  "0.*.*", ">=0.0.3 <0.0.4 || 25.x"]
const matches = []
for (const tool of ["node", "go", "rust", "python"]) for (const version of actual) for (const spec of specs) {
  matches.push(satisfies(tool, spec, version))
}
check("Toolchain comparators", "observation_toolchains", "matches", matches, 3584)
const files = new Map<string, string>([
  ["./literal", "24"],
  [".nvmrc", "# pinned\nv24.22  # why\n"],
  [".tool-versions", "nodejs 24.22.2\ngolang 1.25.0\nruby 3.3.0\n"],
  ["go.mod", "module m\n\ngo 1.22\n\ntoolchain go1.26.0\n"],
  ["old/go.mod", "module m\n\ngo 1.26\n"],
  ["bare/go.work", "module m\n"],
  ["package.json", "{\"volta\":{\"node\":\"24.22.2\"},\"engines\":{\"node\":\"<18\"}}"],
  ["engines/package.json", "{\"engines\":{\"node\":\">=18\"}}"],
  ["bad/package.json", "{"],
  ["none/package.json", "{}"],
  ["old/package.json", "{\"volta\":{\"node\":20},\"engines\":{\"node\":\">=18\"}}"],
  [".ruby-version", "3.3.0\n"],
  ["big/.nvmrc", "blob:0123"],
  ["empty/.nvmrc", "\n# nothing\n"],
  ["custom", ">= 1.0.0"],
  ["other/.tool-versions", "nodejs\nnodejs 24.22.2\n"],
  ["async/.tool-versions", "python\t3.11.2 # optional"]
])
const versions = { node: "24.22.2", go: "1.26.0", python: "3.11.2", ruby: "3.3.0" }
const actions = ["actions/setup-node", "actions/setup-go", "actions/setup-python", "ruby/setup-ruby",
  "actions/cache", "actions/setup-java"]
const requests = ["version-file=", "node-version-file=./", "version=", "bad-file=", "ruby-version=",
  "go-version-file="]
const resolved = []
for (const action of actions) for (const prefix of requests) for (const path of files.keys()) {
  resolved.push(satisfiedBy(action, prefix + path, files, versions))
}
check("Version files", "observation_toolchains", "outcomes", resolved, 612)

const goFiles = [
  "go 1.22\ntoolchain\n  go1.26.0",
  "go 1.22\ntoolchain \n  go1.26.0\n",
  "go\n1.22\n",
  "go 1.22\n toolchain go1.26.0",
  "go 1.22\ntoolchain go1.26.0 # comment",
  "go 1.22\r\ntoolchain\r\ngo1.26.0\r\n",
  "go\u00a01.22\u2028toolchain\u2029go1.24.0",
  "go 1.24\ntoolchain go",
  "go 1.24\ntoolchain go1.22\ntoolchain go1.26.0",
  "toolchain\n# unavailable\ngo 1.22",
  "go  1.22 extra\n go 1.26\n",
  "go 1.26\ntoolchain go1.24.0\u0085"
]
const directives = []
for (const path of ["go.mod", "nested/go.work"]) for (const content of goFiles) {
  for (const go of ["1.22.0", "1.24.0", "1.26.0"]) {
    directives.push(satisfiedBy("actions/setup-go", "go-version-file=" + path, new Map([[path, content]]), { go }))
  }
}
check("Go version directives", "observation_toolchains", "directives", directives, 72)

const setup = body("observation_toolchains")
setup.set(".tool-versions", "python 3.11.2").set(".nvmrc", "24.22").set("go.mod", "go 1.26")
const observed = { node: "24.22.2", python: "3.11.2", go: "1.26.0", java: "21", rust: "1.85.0", zig: "0.13.0" }
const measured = [undefined, {}, observed, { ...observed, python: "3.11.1" }, { ...observed, node: "22.0.0" }]
check("Setup requests", "observation_toolchains", "cases", measured.map(host => checksOf(setup, host)), 5)
check("Artifact preparation", "observation_artifacts", "checks", checksOf(body("observation_artifacts")), 4)

// Read only the literal argv table. Importing HostTools.ts would bring in a
// live process adapter, which this reference test deliberately leaves out.
const report = ["v24.22.2", "pnpm 10.4.0", "1.3.0", "go version go1.26.0", "Python 3.11.2",
  "rustc 1.85.0-nightly (2025-01-01)", "\nopenjdk version \"21\"", "0.13.0", "ruby 3.3.1", "8.0.0"]
const source = readFileSync(join(root, "adapters/HostTools.ts"), "utf8")
const probes = [...source.matchAll(/^  (\["[^"]+", "[^"]+", \["[^"]+"\]\]),?$/gm)].map(([, line], i) => {
  const [tool, program, [arg]] = JSON.parse(line)
  return [tool, program, arg, versionIn(report[i])]
})
check("Fixed probe arguments and version output", "host_tools", "expected", probes, 10)
