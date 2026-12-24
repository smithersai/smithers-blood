// Run inside the pinned Smithers source with its Bun VibeLang loader.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { resolve } from "node:path"

const integration = (name: string) => resolve("packages/smithers/agent/integrations/src/core", name)
const { Schema } = await import(createRequire(resolve("package.json")).resolve("effect"))
const { SmithersError } = await import(resolve("packages/errors/src/SmithersError.vibe"))
const { ERROR_REFERENCE_URL, smithersErrorCodes } = await import(resolve("packages/errors/src/ErrorCode.ts"))
const { IntegrationError, reasons } = await import(integration("IntegrationError.ts"))
const { Failure, fromIntegrationError } = await import(integration("ActionFailure.ts"))
const { eventName, parse, receivedBy, toSignalPayload } = await import(integration("SignalName.ts"))
const { ExternalEvent } = await import(integration("ExternalEvent.ts"))
const executable = resolve(process.argv[2])

let matched = 0
function compare(command: string, input: unknown, expected: unknown, status = 0) {
  const result = Bun.spawnSync([executable, "integration", command], { stdin: Buffer.from(JSON.stringify(input)) })
  assert.equal(result.exitCode, status, result.stderr.toString())
  assert.equal((status === 0 ? result.stderr : result.stdout).toString(), "")
  assert.deepEqual(JSON.parse((status === 0 ? result.stdout : result.stderr).toString()), expected)
  matched++
}

let seed = 81559
const choose = <T>(values: readonly T[]): T => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return values[Math.floor(seed * values.length / 2 ** 32)]!
}
const spaces = ["", " ", "\u2028", "\u00a0", "\ufeff", "\r\n", "\u3000"]
const suffix = ` See ${ERROR_REFERENCE_URL}`
for (let index = 0; index < 80; index++) {
  const code = choose(smithersErrorCodes)
  const summary = choose(["message", "", "a 🚲", "remote\u0085note", "\t \u1680"]) + choose(spaces) +
    (choose([true, false]) ? suffix + choose(spaces) + suffix + choose(spaces) : "")
  const details = choose([undefined, {}, { retry: 1, extra: ["fixture", null] }, JSON.parse('{"__proto__":{"example":true}}')])
  const includeDocsUrl = choose([true, false])
  const error = new SmithersError(code, summary, details, { includeDocsUrl, cause: false })
  compare("error", { code, summary, details, includeDocsUrl }, { error: JSON.parse(JSON.stringify(error)), message: error.message })

  const service = choose(["github", "telegram", "service\u0085value"]) + choose(spaces)
  const event = choose(spaces) + choose(["pull_request.opened", "edited.message", "根.行", "service:deprecated", ""])
  let name: string | undefined
  try { name = eventName(service, event) } catch (failure) {
    compare("signal", { service, event }, JSON.parse(JSON.stringify(failure)), 1)
  }
  if (name !== undefined) {
    compare("signal", { service, event }, { name, receivedBy: receivedBy(service) })
    compare("parse-signal", { name }, parse(name))
    const raw = { source: "example", eventName: name, correlationId: choose([null, "fixture::reference"]),
      payload: { index, text: event }, dedupeKey: `fixture-${index}`, receivedAtMs: 12345678.5 }
    const external = Schema.decodeUnknownSync(ExternalEvent)(raw)
    compare("event", raw, toSignalPayload(external))
  }

  const reason = choose(reasons)
  const facts = { outcomeUnknown: choose([undefined, true, false, "true"]), retryable: choose([true, false, 1]),
    retryAfterMillis: choose([undefined, 0, -1, Number.MAX_SAFE_INTEGER + 1, 1.2, 2500, "12"]),
    deliveredMessageIds: choose([undefined, [], [1, 400], [0, 3], ["1"], [Number.MAX_SAFE_INTEGER], [2.5]]) }
  const reconciles = choose([true, false])
  const description = choose(["network issue", "x".repeat(600), "🚲".repeat(200), "slow response" + suffix])
  const input = new IntegrationError(reason, description, facts)
  const persisted = Schema.encodeSync(Failure)(fromIntegrationError(input, { reconciles }))
  compare("failure", { reason, summary: description, details: facts, reconciles }, persisted)
}
console.log(`Compared ${matched} native integration contracts with the pinned Smithers and Effect behavior.`)
