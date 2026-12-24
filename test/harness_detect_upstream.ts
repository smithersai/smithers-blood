// Run from the pinned Smithers source. The host values below are synthetic.
import assert from "node:assert/strict"
import { posix, resolve, win32 } from "node:path"

const hostPackage = resolve("packages/smithers/agent/harness-detect/src")
const { detectHarnessesWith } = await import(resolve(hostPackage, "Detect.ts"))
const { parseVersionLine } = await import(resolve(hostPackage, "Probe.ts"))
const { harnessModels, harnessModelSpec } = await import(resolve(hostPackage, "Detectors.ts"))
const { HarnessSchema } = await import(resolve("packages/rpc/src/LocalApp.ts"))
const executable = resolve(process.argv[2])

type Entry = { name: string; value: string }
type Fixture = { home: string; platform: string; env: Entry[]; files: string[]; contents: Entry[];
  versions: Entry[]; directories: {path: string; entries: string[]}[] }
const ids = ["claude", "codex", "gemini", "kimi", "opencode", "crush", "amp", "cursor-agent", "hermes", "pi"]

let cases = 0
async function compare(fixture: Fixture) {
  const versions = new Map(fixture.versions.map(entry => [entry.name, entry.value]))
  const contents = new Map(fixture.contents.map(entry => [entry.name, entry.value]))
  const dirs = new Map(fixture.directories.map(entry => [entry.path, entry.entries]))
  const files = new Set(fixture.files)
  const expected = await detectHarnessesWith({
    home: fixture.home, platform: fixture.platform, env: Object.fromEntries(fixture.env.map(entry => [entry.name, entry.value])),
    listDir: (path: string) => dirs.get(path) ?? [], isFile: (path: string) => files.has(path) || contents.has(path),
    readText: (path: string) => contents.get(path) ?? null, version: async (path: string) => versions.get(path) ?? null,
  })
  const result = Bun.spawnSync([executable, "harness", "detect", "--fixture"], { stdin: Buffer.from(JSON.stringify(fixture)) })
  assert.equal(result.exitCode, 0, result.stderr.toString())
  assert.equal(result.stderr.toString(), "")
  const actual = JSON.parse(result.stdout.toString())
  for (const row of actual) HarnessSchema.parse(row)
  assert.deepEqual(actual, expected, JSON.stringify(fixture))
  cases++
}

let seed = 81431
const pick = (len: number) => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return Math.floor(seed * len / 4294967296)
}
const versionExamples = ["\n\x1b[31mv2.0.01-beta+build\x1b[0m text", "unavailable", "plain 👩🏾".repeat(18),
  "\u202e5.2", "\x1b]0;caption\x07C CLI 5.2.5", "\r\u009b\u061c", " \ufeff123.23-0.20 trailing"]
assert.equal(parseVersionLine(versionExamples[0]), "2.0.01-beta+build")
const jwt = "fixture." + Buffer.from('{"email":"seat@example.test"}').toString("base64url") + ".synthetic"

for (let example = 0; example < 144; example++) {
  const windows = pick(3) === 0
  const path = windows ? win32 : posix
  const home = pick(5) === 0 ? "nominal" : windows ? "C:\\Profiles\\Agent" : "/profiles/agent"
  const root = windows ? "D:\\tools" : "/tools"
  const pathDir = windows ? "W:\\nvm-alternative" : "/fallback"
  const nvm = path.join(home, ".nvm", "versions", "node")
  const versions = ["v01.00.0", "v99999999999999999999999.843.1", "v20.5.2", "v4293.1.0\n"]
  const fixture: Fixture = {home, platform: windows ? "win32" : pick(2) === 0 ? "darwin" : "linux", env: [],
    files: [], contents: [], versions: [], directories: [{path: nvm, entries: versions}]}
  fixture.env.push({ name: windows ? "Path" : "PATH", value: [".", "node_modules/.bin", root, pathDir].join(path.delimiter) })
  if (windows) fixture.env.push({name: "PathExt", value: ".EXE;.CMD"})
  for (const id of ids) {
    if (pick(3) === 0) continue
    const rootPath = [root, pathDir, path.join(home, ".local", "bin"), path.join(nvm, versions[pick(versions.length)]!, "bin")][pick(4)]!
    const leaf = id + (windows ? ["", ".cmd", ".exe"][pick(3)] : "")
    const binary = path.join(rootPath, leaf)
    fixture.files.push(binary)
    if (pick(6) > 0) fixture.versions.push({name: binary, value: versionExamples[pick(versionExamples.length)]!})
  }
  const doc = (value: unknown, ...segments: string[]) => fixture.contents.push({name: path.join(home, ...segments), value: JSON.stringify(value)})
  if (pick(2)) doc({oauthAccount: {emailAddress: "\x1b[32mseat@example.test\x1b[0m", organizationName: "Tenant 🧪"}}, ".claude.json")
  if (pick(2)) doc({tokens: {id_token: jwt}}, ".codex", "auth.json")
  if (pick(2)) {
    doc({}, ".gemini", "oauth_creds.json")
    doc({active: "gemini@example.test"}, ".gemini", "google_accounts.json")
  }
  if (pick(2)) doc({"kimi-for-coding": {oauth: [" synthetic "]}, cerebras: false}, ".local", "share", "opencode", "auth.json")
  if (pick(2)) doc({"secret-value": "fixture"}, ".config", "amp", "secrets.json")
  if (pick(2)) doc({"secret-value": "fixture"}, ".hermes", "auth.json")
  if (pick(2)) doc(["fixture-token"], ".pi", "agent", "auth.json")
  if (pick(2)) fixture.env.push({name: "CEREBRAS_API_KEY", value: "fixture-credentials"})
  if (pick(2)) fixture.env.push({name: "ANTHROPIC_API_KEY", value: "fixture-credentials"})
  await compare(fixture)
}

for (const id of [...ids, "opencode-kimi", "opencode-cerebras", "unknown"]) {
  const response = Bun.spawnSync([executable, "harness", "model-spec", id])
  assert.equal(response.exitCode, 0, response.stderr.toString())
  assert.deepEqual(JSON.parse(response.stdout.toString()), harnessModelSpec(id) ?? null)
  const listing = harnessModels(id)?.list
  if (listing !== undefined) {
    const [binary, ...args] = listing
    const path = `/fixture/.local/bin/${binary}`
    const provider = args[1] ?? "provider"
    const model = `${provider}/allowed-model`
    const fixture = {home: "/fixture", files: [path], model_lists: [{ name: [path, ...args].join(" "), value: model }]}
    const models = Bun.spawnSync([executable, "harness", "models", id, "--fixture"], { stdin: Buffer.from(JSON.stringify(fixture)) })
    assert.equal(models.exitCode, 0, models.stderr.toString())
    assert.deepEqual(JSON.parse(models.stdout.toString()), [model])
  }
}

console.log(`Compared ${cases} native harness tables with the pinned Smithers detector and RPC schema.`)
