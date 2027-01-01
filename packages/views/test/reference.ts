// Compare a compiled, single-dependency consumer with the pinned pure modules.
import { deepStrictEqual as equal, ok } from "node:assert"
import { Option, Schema } from "effect"
import * as Home from "./Home.ts"
import * as Interactions from "./Interactions.ts"
import * as Bridge from "./Bridge.ts"
import * as Docs from "./Docs.ts"

const link = { label: "Docs", url: "/guide" }
const blocks = [
  { type: "text", title: "News", text: "Long\ntext" },
  { type: "links", links: [link] },
  { type: "flows" },
  { type: "prompt", flow: "ci.smoke/retry_1", title: "CI", placeholder: "Describe the change" },
  { type: "markdown", path: "src/guide.md" },
  { type: "stack" },
  { type: "app", flow: "review", title: "Reviews", picture: "review" },
  { type: "view", flow: "summary" },
  { type: "hero", title: "Home", tagline: "See more", text: "Today", install: "example", actions: [link], announcement: link },
  { type: "code", title: "Sample", file: "page.html", code: "<h1>Example</h1>", language: "html" },
  { type: "cards", cards: [{ title: "Example", url: "/a", text: "Read", label: "Docs" }], more: link },
  { type: "stats", stats: [{ label: "Stars", value: "3" }] },
  { type: "releases", releases: [{ name: "v1", url: "/release", date: "2000-02-29", summary: "First" }], more: link },
  { type: "issues" }, { type: "runs" }, { type: "action", flow: "ci", title: "Test", key: "t" },
]
const copies = (size, value) => Array.from({ length: size }, () => value)
const homes = ["", "no", "null", "{}", "0", "[]", '{"x":}', '{"blocks":null}']
const home = value => homes.push(JSON.stringify(value))
const one = item => home({ blocks: [item] })
home({ blocks, docs: "https://docs.example/llms.txt", contributors: "anyone" })
home({ blocks: [], sections: [] })
home({ blocks: [], contributors: null })
home({ sections: [{ title: null, blocks: [] }] })
home({ sections: [{ blocks: [] }, null] })
home({ sections: [] })
home({ sections: [{ title: "raw", audience: "other", blocks }] })
home({ blocks: [null] })
home({ blocks: [{ type: "future" }, ...blocks, { type: "" }] })
for (const contributors of ["anyone", "role"]) home({
  contributors, sections: Home.audiences.map(audience => ({ audience, title: audience, blocks: [blocks[0], blocks[3]] })),
})
for (const n of [0, 1, 7, 8, 9]) home({ sections: copies(n, { blocks: [] }) })
for (const n of [0, 1, 31, 32, 33]) home({ blocks: copies(n, { type: "anotherKind" }) })
for (const original of blocks) {
  one({ ...original, extra: { ignored: true } })
  for (const key of Object.keys(original)) {
    for (const value of [null, undefined, false, "", "a\nb", "a < b", "x".repeat(121)]) {
      one({ ...original, [key]: value })
    }
  }
}
for (const n of [0, 1, 3, 4, 6, 7, 12, 13]) {
  one({ type: "hero", title: "X", actions: copies(n, link) })
  one({ type: "stats", stats: copies(n, { value: "1", label: "X" }) })
  one({ type: "links", links: copies(n, link) })
  one({ type: "cards", cards: copies(n, { title: "X" }) })
}
for (const title of ["🪴".repeat(60), "🪴".repeat(61), "<tag>", "a < b", "a <!--", "</Z", "x\r", "a?"]) {
  one({ type: "hero", title })
}
for (const path of ["a.md", "space here.md", "é/🤖", "../a", "", "a//b", "a:b", "a/b/", "z#q", "a\\b", "/a", "x%.md"]) {
  one({ type: "markdown", path })
}
for (const url of ["/", "/a", "/a?b#c", "//two", "/a b", "/a%20b", "/a%20%zz", "https://", "http://host:0",
  "https://host:65536", "HTTPS://EXAMPLE.test", "https://例え.test/café", "file:///none", "guide", "https://[broken",
  "https://example.test/path" + "x".repeat(2050)]) {
  one({ type: "links", links: [{ label: "X", url }] })
  home({ blocks: [], docs: url })
}
for (const date of ["0000-02-29", "0001-02-29", "1900-02-29", "2000-02-29", "2028-04-31", "2028-09-30",
  "2025-00-20", "2000-13-01", "2000-01-00", "2000-1-1", "today"]) {
  one({ type: "releases", releases: [{ name: "v", date, url: "/v" }] })
}
const attributes = ["", "Move", "go", "Go", ":x", "a:", "a:b:c", "a:b\nc", "x:?", "b".repeat(33), "constructor"]
for (let i = 0; i < 100; i++) attributes.push(`go_${i}:${"📎".repeat(i + 38)}`)
const events = { cell: { kind: "state" }, ask: { kind: "message", label: "Review" } }
const declarations = [
  events, {}, null, [], { "": events.cell }, { "1a": events.cell }, { x: { kind: "unknown" } },
  { toString: events.cell }, { constructor: events.ask }, { ask: { kind: "message" } },
  ...[0, 1, 79, 80, 81].map(n => ({ a: { kind: "message", label: "a".repeat(n) } })),
  ...[31, 32, 33].map(n => Object.fromEntries(copies(n, events.cell).map((x, i) => ["x" + i, x]))),
].map(x => JSON.stringify(x))
const frames = []
function frame(message, window = [5, 15000], now = 10000) {
  frames.push({ message: JSON.stringify(message), window, now })
}
const send = params => ({ jsonrpc: "2.0", method: "smithers/interaction", params })
const heights = [-1, 0, 1, 79, 80, 111.4, 479.5, 480, 481, 1000000, 1000001]
for (const height of heights) frame({ jsonrpc: "2.0", method: "ui/notifications/size-changed", params: { height } })
for (const malformed of [null, {}, 0, { method: "smithers/interaction" }, { ...send({ event: "cell" }), jsonrpc: "1.0" }]) frame(malformed)
for (const event of ["cell", "ask", "other", "constructor", "toString", "Cell", ""]) {
  for (const arg of [undefined, "", "4", "a:b", "x".repeat(257), null, 4]) {
    frame(send({ event, arg, values: { amount: 10.5, ok: false, name: "É" } }))
  }
}
for (const values of [null, [], {}, "text", { n: {} }, { x: null }, { ["x".repeat(128)]: 0 }, { ["y".repeat(129)]: 0 },
  ...[63, 64, 65].map(n => Object.fromEntries(Array.from({ length: n }, (_, i) => ["x" + i, i]))),
  ...[16375, 16376, 16377].map(n => ({ x: "x".repeat(n) })), { x: "🪴".repeat(4095) }]) {
  frame(send({ event: "ask", values }))
}
for (let i = 0; i < 30; i++) {
  const window = Array.from({ length: i }, (_, j) => 1000 + j)
  for (const now of [999, 1500, 1999, 2000, 2010, 2021]) frame(send({ event: "cell" }), window, now)
}
const marker = "offline-example-mount-01"
const mounts = []
for (const id of [0, "0", -2, 2.5, null, [], "s".repeat(64), "s".repeat(65), 9007199254740992]) {
  for (const nonce of [marker, "", "other"]) {
    mounts.push({ marker, message: JSON.stringify({ jsonrpc: "2.0", id, method: "ui/initialize", params: { nonce } }) })
  }
}

const catalogs = []
const queries = ["", "?", "retry", "install", "prefix", "lib Guides", "Trying", "retry retry Retry", "Café", "é", "東京", "ref 12"]
const text = [
  "# Library", "> A small guide", "## Guides", "- [Install](install.md): Set up the library",
  "- [Retrying](/retry?key#id): Retry failed tasks", "- [Trying it out](/start)",
  "- [Duplicate](/retry#top)", "- [Other](https://other.test/foo)", "- [Nested](../foo(a(b))) : See [A](url)",
  "- [Bad]()","- [Bad](space here)", "- [Bad](url) description", "- [Bad](url(x)", "- [Bad](url))",
  "```md", "+ [Hidden](secret.md)", "```", "~~~code `form`", "* [Hidden 2](/two)", "~~~", "```inline```",
  "## Reference", "* [Café 12](/a): 日本 東京", "+ [Extended](d/../more.md): More guides",
  "- [Path](/café.md)", "- [Network path](//docs.test/welcome)", "- [Map](../api/map_(array).md)",
].join("\r\n")
for (const base of ["https://docs.test/guides/llms.txt", "https://DOCS.test:443", "http://docs.test:8080/guide",
  "ftp://docs.test/llms.txt", "invalid"]) for (const limit of [0, 1, 3, 5, 100]) {
  catalogs.push({ base, text, queries, limit, path: "/retry" })
}
for (let i = 0; i < 12; i++) {
  const lines = ["# Roadmap", " >  Docs", "## Reference"]
  for (let n = 0; n < 30; n++) {
    const title = ["Install", "Retry", "Trying", "Prefix", "Library", "Install guide"][(i * 3 + n) % 6]
    lines.push(`- [${title} ${n}](/${n}.md): ${["ref 12", "install", "postfix", "Café", "retry recipes", "Guides"][(n * i) % 6]}`)
  }
  catalogs.push({ text: lines.join("\n"), base: "https://example.test/index", queries, limit: i + 1, path: "/3.md" })
}
catalogs.push({
  text: "- [ΚΟΣΜΟΣ](/a)\n- [İstanbul](/b)\n- [東京](/c)\n- [ⓐⓑ](/d)\n- [ΣΊΣΥΦΟΣ](/e)",
  base: "https://docs.test", queries: ["κοσμος", "ΚΟΣΜΟΣ", "κόσμος", "İSTANBUL", "İstanbul", "東京", "ⓐⓑ", "σίσυφος"],
  limit: 5, path: "/d",
})
const fixtures = { homes, attributes, declarations, declared: JSON.stringify(events), frames, mounts, heights, catalogs }
const result = Bun.spawnSync([process.argv[2]], {
  stdin: Buffer.from(JSON.stringify(fixtures)), stdout: "pipe", stderr: "pipe", maxBuffer: 8 * 1024 * 1024,
})
if (result.exitCode !== 0) throw new Error("consumer " + result.exitCode + " " + result.stderr.toString())
const actual = JSON.parse(result.stdout.toString())
function compare(key, expected, cases) {
  equal(actual[key].length, expected.length)
  for (const [i, value] of expected.entries()) {
    try { equal(actual[key][i], value) }
    catch (error) {
      console.error(key, i, JSON.stringify(cases[i] ?? null).slice(0, 210))
      throw error
    }
  }
  console.log(key, expected.length)
}
equal(actual.kinds, Home.kinds)
equal(actual.live, Home.liveKinds)
equal(actual.audiences, Home.audiences)
const parsed = homes.map(Home.read)
ok(parsed[8]._tag === "Declared" && parsed[8].sections[0].blocks.length === 16)
compare("homes", parsed, homes)
compare("visible", parsed.flatMap(home => home._tag === "Declared" ?
  Home.audiences.map(level => Home.visible(home.sections, Home.widen(level, home.contributors))) : []), [])
const decoded = attributes.map(x => Option.getOrNull(Interactions.parse(x)))
compare("events", decoded, attributes)
compare("attributes", decoded.map(x => x === null ? null : Interactions.format(x)), attributes)
compare("declarations", declarations.map(x => Schema.is(Interactions.Declared)(JSON.parse(x))), declarations)
compare("frames", frames.map(({ message, now, window }) =>
  Bridge.receive({ message: JSON.parse(message), now, window, declared: events })), frames)
compare("mounts", mounts.map(({ message, marker }) => {
  const request = Option.getOrNull(Bridge.acceptInitialize(JSON.parse(message), marker))
  return request && Bridge.initializeResult(request, { html: "local", theme: "dark", size: "inline" })
}), mounts)
compare("heights", heights.map(Bridge.inlineFrameHeight), heights)
compare("catalogs", catalogs.map(({ text, base, queries, path, limit }) => {
  const index = Docs.parse(text, base)
  return { index, page: Docs.find(index, path) ?? null, hits: queries.map(query => Docs.search(index, query, limit)) }
}), catalogs)
console.log("queries", catalogs.length * queries.length)
