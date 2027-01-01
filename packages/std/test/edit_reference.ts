// Offline parity oracle. Only upstream tools and a byte map participate.
// No filesystem, language server, shell or machine client is provided.
import { Effect, FileSystem, Path, PlatformError } from "effect"
import * as Write from "@smthrs/std/Write"
import * as Edit from "@smthrs/std/Edit"
import * as Patch from "@smthrs/std/ApplyPatch"
import * as Read from "@smthrs/std/Read"
import { StdError } from "@smthrs/std/StdError"
import * as Coding from "./.smithers/flows/coding/filesystem.ts"
import * as Text from "./packages/smithers/agent/std/src/internal/ApplyPatch.ts"
import { createHash } from "node:crypto"

function emit(label: string, data: unknown) {
  const json = JSON.stringify(data)
  if (process.argv.includes("--rows")) console.log(label, json)
  console.log(label, createHash("sha256").update(json).digest("hex"))
}
const declarations = [Write, Edit, Patch].map(
  ({ name, description, capabilities, effects, activity, presentation }) => ({
    name,
    description,
    capabilities,
    effects,
    activity,
    presentation,
  }),
)
emit("editing", [
  declarations,
  Write.effectsFor({ path: "new", content: "ok" }),
  Edit.effectsFor({ path: "a", oldString: "a", newString: "b" }),
  Patch.effectsFor({ input: "bad" }),
])
const encoder = new TextEncoder()
const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true })
const wrap = (s: string) => "*** Begin Patch\n" + s + "\n*** End Patch"
const patches = [
  "",
  "bad",
  "*** Begin Patch",
  "*** Begin Patch\n*** End Patch",
  wrap("*** Update File: a"),
  wrap("*** Update File: a\n@@"),
  wrap("*** Update File: a\n@@\n@@"),
  wrap("*** Update File: a\n@@\n*** End of File"),
  wrap("*** Update File: a\n@"),
  wrap("*** Update File: a\n+a\n?"),
  wrap("*** Update File: a\n+a\n*** End of File\n+b"),
  wrap("*** Environment ID:"),
  wrap("*** Environment ID: a\n*** Environment ID:b"),
  wrap("*** Add File: x\ntrash"),
  wrap("*** Delete File: x\n+no"),
  wrap("*** Add File: a\n+new\n*** Delete File: a"),
  wrap("*** Update File: a\n*** Move to: b\n@@ header\n \n*** Add File: c"),
  wrap("*** Update File: a\n *** End Patch"),
  "<<'EOF'\n" + wrap("*** Environment ID: test\n*** Add File: x\n+x") + "\nEOF",
  '<<"EOF"\n' + wrap("*** Delete File: a") + "\nEOF",
  "<<EOF\n*** Begin Patch\nbad\nEOF",
  wrap("*** Update File: x\n-old\n+new\n*** End of File\n").replaceAll("\n", "\r\n"),
]
emit(
  "parse",
  patches.map((patch) => {
    try {
      const p = Text.parsePatch(patch)
      return [p.environmentId ?? null, Patch.paths(patch)]
    } catch (e) {
      if (e instanceof Text.ParseError) return e.message
      throw e
    }
  }),
)

const updateRows: unknown[] = []
for (const eol of ["\n", "\r\n"])
  for (const suffix of ["", "\n", "\r\n", "\n\n"]) {
    for (const context of ["  “context”  ", '"context"', "context", "x", "a", "–x", "one\u00a0two"]) {
      for (const match of ["  “context”  ", '"context"', "context", "x", "a", "-x", "one two"]) {
        for (const mode of [0, 1, 2]) {
          const original = "start" + eol + context + eol + "end" + suffix
          const oldLines = mode === 1 ? [match] : ["start", match, "end"]
          const newLines = mode === 1 ? ["a", match, "b"] : ["first", match, "final"]
          try {
            updateRows.push(
              Text.deriveNewContents(original, "p", [
                { changeContext: undefined, oldLines, newLines, isEndOfFile: mode === 2 },
              ]),
            )
          } catch (e) {
            if (e instanceof Text.ComputeReplacementsError) updateRows.push(e.message)
            else throw e
          }
        }
      }
    }
  }
emit("update", updateRows)

const program = Effect.gen(function* () {
  const path = yield* Path.Path
  function fixture(initial: Record<string, string>) {
    const files = new Map(Object.entries(initial).map(([name, body]) => [name, encoder.encode(body)]))
    const key = (name: string) => path.normalize(name)
    const read = (name: string) => files.get(key(name))
    const value = (name: string) => (read(name) === undefined ? null : decoder.decode(read(name)))
    const missing = (name: string) =>
      PlatformError.systemError({ _tag: "NotFound", module: "FileSystem", method: "stat", pathOrDescriptor: name })
    const seen: unknown[] = []
    const fs: Read.VersionedFileSystem = {
      ...FileSystem.makeNoop({
        stat: (name) =>
          read(name) === undefined
            ? Effect.fail(missing(name))
            : Effect.succeed({ type: "File", size: BigInt(read(name)!.length) } as FileSystem.File.Info),
        readFile: (name) => (read(name) === undefined ? Effect.fail(missing(name)) : Effect.succeed(read(name)!)),
        realPath: (name) => Effect.succeed(key(name)),
      }),
      [Read.Preconditions]: {
        record: () => Effect.void,
        validate: (_paths, session) => (session === "run" ? Effect.void : Effect.die("missing session")),
        prepare: (paths, session) =>
          Effect.sync(() => {
            if (session !== "run") throw Error("missing session")
            return {
              read: (name: string) =>
                read(name) === undefined
                  ? Effect.fail(
                      new StdError({ code: "not_found", path: name, message: "File not found: " + name }),
                    )
                  : Effect.succeed(read(name)!.slice()),
              commit: (changes) =>
                Effect.sync(() => {
                  seen.push(
                    changes.map(({ path, content, metadataFrom }) => [
                      path,
                      content === null ? null : decoder.decode(content),
                      metadataFrom ?? null,
                    ]),
                  )
                  for (const change of changes) {
                    if (!paths.map(key).includes(key(change.path))) throw Error("unprepared")
                    if (change.content === null) files.delete(key(change.path))
                    else files.set(key(change.path), change.content)
                  }
                }),
            }
          }),
      },
    }
    function call<A>(effect: Effect.Effect<A, StdError, FileSystem.FileSystem | Path.Path>) {
      return effect.pipe(
        Effect.provideService(FileSystem.FileSystem, fs),
        Effect.provideService(Read.ReadSession, "run"),
        Effect.match({
          onSuccess: (result) => result,
          onFailure: ({ code, message, path }) => ({ code, message, path }),
        }),
      )
    }
    return { call, value, seen, fs, files }
  }

  // Exercise the actual run ledger with an isolated in-memory provider.
  // No daemon, platform file service or subprocess can handle a request.
  const ledger = fixture({ x: "\uFEFFa\r\nb\n", y: "bye" })
  const digest = (value: Uint8Array | undefined) =>
    value === undefined ? "absent" : createHash("sha256").update(value).digest("hex")
  const guarded = Coding.make(
    { repositoryPath: "/virtual" } as Parameters<typeof Coding.make>[0],
    ledger.fs,
    {
      spawn() {
        throw Error("unexpected process")
      },
    } as unknown as Parameters<typeof Coding.make>[2],
    "/virtual",
    {
      read: (name) => Effect.succeed(ledger.files.get(name)),
      commit: (_session, changes) =>
        Effect.sync(() => {
          for (const change of changes)
            if (digest(ledger.files.get(change.path)) !== change.base_digest) throw Error("precondition")
          for (const change of changes) {
            if (change.content === null) ledger.files.delete(change.path)
            else ledger.files.set(change.path, change.content)
          }
        }),
    },
  )
  function guardedCall<A>(session: string, effect: Effect.Effect<A, StdError, FileSystem.FileSystem | Path.Path>) {
    return effect.pipe(
      Effect.provideService(FileSystem.FileSystem, guarded),
      Effect.provideService(Read.ReadSession, session),
      Effect.match({
        onSuccess: (value) => value,
        onFailure: ({ code, message, path, base_digest, current_digest }) => ({
          _tag: "@smthrs/std/StdError",
          code,
          message,
          path,
          base_digest,
          current_digest,
        }),
      }),
    )
  }
  const preconditions = []
  preconditions.push(yield* guardedCall("", Write.run({ path: "z", content: "new" })))
  preconditions.push(yield* guardedCall("writer", Write.run({ path: "./x", content: "before read" })))
  preconditions.push(yield* guardedCall("writer", Read.run({ path: "x", limit: 1 })))
  preconditions.push(yield* guardedCall("other", Read.run({ path: "x" })))
  preconditions.push(yield* guardedCall("writer", Write.run({ path: "./x", content: "first\n" })))
  preconditions.push(
    yield* guardedCall("writer", Edit.run({ path: "x", oldString: "first", newString: "second" })),
  )
  preconditions.push(yield* guardedCall("other", Write.run({ path: "x", content: "lost update" })))
  preconditions.push(
    yield* guardedCall("writer", Patch.run({ input: wrap("*** Delete File: x\n*** Delete File: y") })),
  )
  preconditions.push(yield* guardedCall("writer", Read.run({ path: "y" })))
  preconditions.push(
    yield* guardedCall("writer", Patch.run({ input: wrap("*** Delete File: x\n*** Delete File: y") })),
  )
  preconditions.push(yield* guardedCall("other", Write.run({ path: "x", content: "resurrection" })))
  preconditions.push(yield* guardedCall("writer", Write.run({ path: "x", content: "recreated" })))
  emit("preconditions", preconditions)
  const edits: unknown[] = []
  for (const original of [
    "",
    "\uFEFFa\r\nb\r\nc\r\n",
    "a\na\nb\n",
    "👩‍🚀\nñ\n  b    c\nlast",
    "aa\na\na",
    "b  \n\tc\td\ne\ne\n",
    "a\r\nb\nc",
  ]) {
    for (const oldString of ["a", "a\na", "  b c", "b\nc d", "z\nc d", "\n", "b\r", "👩‍🚀", ""])
      for (const all of [false, true]) {
        const f = fixture({ x: original })
        const result = yield* f.call(Edit.run({ path: "x", oldString, replaceAll: all, newString: "🩸\n🦊" }))
        edits.push([result, f.value("x")])
      }
    for (const startLine of [1, 2, 4])
      for (const endLine of [1, 2, 3, 5])
        for (const expect of [undefined, "a", "b\r", "z\nc"]) {
          const f = fixture({ x: original })
          const result = yield* f.call(Edit.run({ path: "x", startLine, endLine, expect, newString: "X\r\nY\nZ" }))
          edits.push([result, f.value("x")])
        }
  }
  emit("edits", edits)
  const f = fixture({ a: "\uFEFFone\r\ntwo\r\n", gone: "obsolete", m: "start\nend", e: "" })
  const results = []
  results.push(yield* f.call(Write.run({ path: "dir/🐾", content: "日本語\n" })))
  results.push(yield* f.call(Write.run({ path: "e", content: "again" })))
  results.push(yield* f.call(Edit.run({ path: "a", oldString: "one", newString: "first" })))
  results.push(
    yield* f.call(
      Patch.run({
        input: wrap(
          "*** Delete File: gone\n*** Add File: added\n+1\n+2\n*** Update File: a\n@@ first\n-two\n+second\n*** Update File: m\n*** Move to: folder/m\n@@ start\n+here",
        ),
      }),
    ),
  )
  for (const body of [
    "*** Update File: a\n@@ absent\n+1",
    "*** Update File: a\n-missing\n+1",
    "*** Delete File: xxx",
    "*** Update File: xxx\n-none\n+x",
    "*** Update File: a\n-missing\n+1\n*** Delete File: ./a",
    "*** Add File: a\n+reset",
  ]) {
    results.push(yield* f.call(Patch.run({ input: wrap(body) })))
  }
  emit("flow", results)
  emit("batches", f.seen)
})
await Effect.runPromise(program.pipe(Effect.provide(Path.layer)))
