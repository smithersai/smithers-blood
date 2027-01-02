// Pin the actual registry-to-core adapter, including the distinction between
// an inherited ceiling and a deny-all one. Only inert in-memory sources.
import * as Markdown from "@smthrs/core/Markdown"
import * as M from "@smthrs/registry/MarkdownFlow"
import * as Descriptor from "@smthrs/registry/Descriptor"
import { Option, Result } from "effect"
import { createHash } from "node:crypto"

const args = ["", "topic", '{"branch":"東京","tone":"  "}', ' {"branch":"[args.tone]","tone":"short"}', '{"bad":"secret"}']
const cases = [
  "",
  "capabilities: []\ndisable-model-invocation: true\n",
  "capabilities: ['*']\nplacement: client\ndeadline: 1.5 seconds\n",
  "capabilities: ['fs:read:src/**', 'fs:read:src/**']\nmodel: [fast, smart, fast]\nflows: [test, lint]\neffects: {reads: [z, a, z], mode: expected, onConflict: lane}\n",
  "capabilities: ['fs:write:out/**']\nmodel: precise\neffects: {writes: [out], tier: sealed}\nbudget: {tokens: 100, onExceeded: park}\ndeadline: 30 seconds\nsandbox: {provider: container, network: none}\n",
  "allowed-tools: Read Glob\nmetadata: {smithers.input.branch: main, smithers.input.tone: plain}\n",
]
const rows = []
for (const undeclaredCapabilities of ["all", "none"] as const) {
  for (const extra of cases) {
    const text = "---\nname: a\ndescription: Preview\n" + extra + "---\nReview [args.branch] [args.tone]"
    const baseDirectory = "/x/a"
    const item = M.fromMarkdown({
      text, path: baseDirectory + "/flow.mdx", baseDirectory, dirBasename: "a", name: Option.some("a"),
      naming: "path", provenance: new Descriptor.Provenance({ source: "x", root: "/x" }), undeclaredCapabilities,
    })
    const descriptor = Option.getOrThrow(item.descriptor)
    const metadata = M.toCoreFrontmatter(descriptor)
    const body = M.loadBody(text, baseDirectory)
    const flow = Markdown.lowerMarkdown(metadata, M.renderPrompt(body, {args: ""}))
    const prompts = args.map((args) => {
      const filled = M.fillInputs(body, {args})
      return Result.isFailure(filled) ? null : M.renderPrompt(filled.success, {args: body.inputs ? "" : args})
    })
    rows.push({
      name: flow.name, description: flow.description, models: Array.isArray(flow.model) ? flow.model : [flow.model],
      flows: flow.flows, capabilities: metadata.capabilities === undefined ? null : flow.capabilities,
      invocable: metadata.modelInvocable, tier: flow.effects!.tier, reads: flow.effects!.reads,
      writes: flow.effects!.writes, mode: flow.effects!.mode, conflict: flow.effects!.onConflict,
      deadline: metadata.deadline ?? null, tokens: flow.budget?.tokens ?? null,
      placement: metadata.placement ?? null, provider: flow.sandbox?.provider ?? null, prompts,
    })
  }
}
if (process.argv.includes("--show")) console.error(JSON.stringify(rows))
console.log(createHash("sha256").update(JSON.stringify(rows)).digest("hex"))
