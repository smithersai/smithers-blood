// Test adapter only. Capture the pinned TypeScript protocol's own serialization.
// There is no HTTP client here. Media.image wraps a URL as a value.
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"
import assert from "node:assert/strict"

const dir = resolve(process.argv[2])
const load = (file: string) => import(pathToFileURL(resolve(dir, "src", file)).href)
const { Effect, Result } = await import(Bun.resolveSync("effect", dir))
const { Media } = await load("media.ts")
const { protocol } = await load("protocols/alibaba-video.ts")
const answers = []
for (const row of await Bun.stdin.json()) {
  const body = protocol.start.body.from({
    model: { id: row.model },
    prompt: row.prompt,
    start: row.frame ? Media.image(new URL(row.frame), "image/png") : undefined,
    duration: row.duration ?? undefined,
    aspect: row.aspect || undefined,
    resolution: row.resolution || undefined,
    http: row.extra ? { body: JSON.parse(row.extra) } : undefined,
  })
  const answer = await Effect.runPromise(Effect.result(body))
  if (Result.isFailure(answer)) {
    assert.equal(answer.failure.reason._tag, "Unsupported")
    answers.push({ name: row.name, value: "unsupported" })
  } else {
    assert.equal(answer.success.type, "json")
    answers.push({ name: row.name, value: answer.success.value })
  }
}
console.log(JSON.stringify(answers))
