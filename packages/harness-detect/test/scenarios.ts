
// Linked by reference.py with the actual pinned TypeScript modules.
// Nothing here touches a machine's installations, files, or environment.
let randomState = 0xd32ab87
const pick = <T>(choices: readonly T[]): T => {
  randomState = (Math.imul(randomState, 1664525) + 1013904223) >>> 0
  return choices[Math.floor((randomState / 4294967296) * choices.length)]!
}
const coin = () => pick([false, true])
const variables = (object: Record<string, string>) =>
  Object.entries(object).map(([name, value]) => ({ name, value }))
const valid = {
  account: "active", billing: "subscription", scope: "granted", reachable: true, quota: "available"
}
const uncertain = {
  supported: "unknown", account: "unseen", billing: null, scope: false, reachable: "yes", quota: "unknown"
}
const observe = () => pick([
  {}, valid, valid, uncertain, { ...valid, billing: "metered" },
  {
    supported: pick([undefined, true, false]), account: pick(["active", "expired", "signed-out", "maybe"]),
    billing: pick(["subscription", "metered", "maybe"]), scope: pick(["missing", "granted", null]),
    reachable: pick([true, false, undefined, 1]), quota: pick(["exhausted", "available", "rate-limited", null])
  }
])
const requestFor = (index: number) => {
  const ids = Array.from({ length: 9 }, () => pick(HARNESS_IDS))
  const candidates = index % 13 === 0 ? [] : index % 7 === 0 ? [...HARNESS_IDS].reverse() : [...ids, ids[0]]
  const trigger = index % 11 === 0 ? undefined : pick(["onboarding", "workflow"])
  return {
    trigger, candidates, ...(index % 4 === 0 ? {bound: pick(HARNESS_IDS)} : {}),
    allowMetered: coin(), personal: coin()
  }
}
const catalog = {
  ids: HARNESS_IDS, subscriptions: SUBSCRIPTION_HARNESS_IDS, detectors: DETECTORS,
  keys: PROBE_ENV_KEYS, version_ms: VERSION_TIMEOUT_MS, version_limit: VERSION_MAX_LENGTH,
  account_limit: ACCOUNT_MAX_LENGTH, kimi: OPENCODE_KIMI_MODEL, cerebras: OPENCODE_CEREBRAS_MODEL
}
const selections = []
for (let i = 0; i < 384; i++) {
  const request = requestFor(i)
  const evidence = Object.fromEntries(HARNESS_IDS.map(id => [id, observe()]))
  const rows = HARNESS_IDS.filter(() => pick([false, true, true, true])).map(id => ({
    id, status: pick(["signed-in", "signed-in", "api-key", "unavailable", "binary-only"]),
    displayName: "omit", binary: "/never/a/command", account: { label: "omit" },
    version: null, launch: {argv: []}
  }))
  if (rows.length && i % 3 === 0) rows.push({...rows[0], status: "signed-in"})
  selections.push({ input: {request, evidence, rows}, expected: selectHarness(request, rows, evidence) })
}
const textExamples = [
  "  \uFEFF\n v3.1.4-dev+r3 tail", "  \x1B]0;hidden\x07x\u061cy\u2069 ",
  "\x1B[31mv4.02\x1B[0m", "\x1B[", "a\u0085b", "\u0000\u001f\u007f\u009f", "é😽",
  "\x1B]no terminator", "ℤ".repeat(63) + "🐈", "ℤ".repeat(62) + "🐈", "1" + "7".repeat(110) + ".91",
  "  2...7.11.3_ℤ", "\u200B", "\u2000", "\u202f", "\x1B]a\x1B\\second", "\n  v9.12-rc11"
]
const texts = []
for (let i = 0; i < 160; i++) {
  const value = i < textExamples.length ? textExamples[i] :
    Array.from({length: 7}, () => pick(textExamples)).join("")
  texts.push({ input: value, expected: {
    display: sanitizeDisplayText(value), version: parseVersionLine(value)
  }})
}
const hosts = []
for (let i = 0; i < 128; i++) {
  const windows = i % 3 === 0
  const platform = windows ? "win32" : pick(["darwin", "linux"])
  const path = windows ? win32 : posix
  const home = windows ? pick(["C:\\Profiles\\Fixture", "\\\\host\\share\\user", "C:user", "\\root", "C:/home/fixture/"]) :
    pick(["/fixture", "/fixture/", "/fixture/stale/..", "relative", "/fixture", ""])
  const nvm = path.join(home, ".nvm", "versions", "node")
  const entries = [
    "v2.1.0", "v02.001.000", "9007199254740993.1.0", "9007199254740992.2.0",
    "v1.2.30\n", "v2.0.1-tag", "../external", "", "v12.9.0", "v12.10.0"
  ]
  const bin = windows ? "D:\\tools" : "/tools"
  const search = windows ? ["", "\\missing", "D:partial", ".", bin, "//host/share/bin"] :
    ["", ".", "./inert", bin, "/never"]
  const env: Record<string,string> = {
    [windows && coin() ? "pAtH" : "PATH"]: search.join(path.delimiter),
    ...(windows ? {OS: "Windows_NT", PathExt: ".EXE;.CMD;../path"} : {}),
    ...(i % 4 === 0 ? {XDG_CONFIG_HOME: path.join(home, "config/child/..")} : {}),
    ...(i % 6 === 0 ? {XDG_DATA_HOME: path.join(home, "data")} : {}),
    ...(i % 5 === 0 ? {CLAUDE_CONFIG_DIR: "relative"} : {}),
    OTHER: "omit", LANG: "en_US", TZ: "UTC", NO_COLOR: "0", TMPDIR: "",
  }
  for (const key of ["CEREBRAS_API_KEY", "KIMI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "AMP_API_KEY"]) {
    if (coin()) env[key] = pick(["inert-value", "", "  "])
  }
  const files: string[] = []
  const versions: Record<string,string> = {}
  for (const name of new Set(DETECTORS.map(row => row.binary))) {
    if (!coin() && !coin()) continue
    const place = pick([bin, bin, path.join(nvm, "v2.1.0", "bin"), path.join(home, ".local", "bin")])
    const found = path.join(place, name + (windows ? pick([".exe", ".cmd", ""]) : ""))
    files.push(found)
    if (coin()) versions[found] = pick(textExamples)
  }
  const contents: Record<string,string> = {}
  const put = (leaf: string, value: unknown) => {
    if (coin()) contents[path.join(home, leaf)] = JSON.stringify(value)
  }
  put(".claude.json", { oauthAccount: {emailAddress: pick(textExamples), organizationName: "Z".repeat(254) + "😽!"} })
  put(".gemini/oauth_creds.json", {})
  put(".gemini/google_accounts.json", {active: "fixture@example.test"})
  put(".kimi/credentials/kimi-code.json", {})
  put(".hermes/config.yaml", {})
  put(".pi/agent/auth.json", [[], ["fixture-marker"]])
  put(".cursor/auth.json", { fixture: true })
  for (const root of [".config", "config"]) {
    put(root + "/amp/secrets.json", ["fixture-marker"])
    put(root + "/cursor/auth.json", [{ fixture: "marker" }])
    put(root + "/crush/crush.json", { nested: { fixture: "marker" } })
  }
  for (const root of [".local/share", "data"]) {
    put(root + "/opencode/auth.json", {
      "  fixture\u2067 ": ["marker"], "kimi-for-coding": [], "cerebras": {marker: "inert"}, unused: null
    })
  }
  const request = requestFor(i)
  const evidence = Object.fromEntries(HARNESS_IDS.map(id => [id, observe()]))
  const fixture = {
    platform, home, env: variables(env), files, contents: variables(contents), versions: variables(versions),
    directories: [{path:nvm, entries}]
  }
  const host = {
    platform, home, env, evidence,
    listDir: (p: string) => p === nvm ? entries : [],
    isFile: (p: string) => files.includes(p) || Object.hasOwn(contents, p),
    readText: (p: string) => contents[p] ?? null,
    version: async (p: string) => versions[p] ?? null
  }
  const only = i % 4 === 1 ? undefined : i % 8 === 2 ? [] : request.candidates
  const id = i % 5 === 0 ? "unknown" : pick(HARNESS_IDS)
  const name = pick(["../bad", "", "claude", "opencode", "pi", "cursor-agent", "a\0b"])
  hosts.push({
    input: {fixture, request, evidence, only, id, name},
    expected: {
      rows: await detectHarnessesWith(host, only), selection: await selectHarnessWith(host, request),
      dirs: harnessCandidateDirs(host), found: findBinary(name, host),
      version_env: probeEnv(env, platform), model_env: modelProbeEnv(id, env),
      models: harnessModels(id) ?? null, model_spec: harnessModelSpec(id) ?? null
    }
  })
}
console.log(JSON.stringify({catalog, selections, hosts, texts}))
