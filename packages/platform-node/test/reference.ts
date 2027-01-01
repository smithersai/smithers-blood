// Use the pinned file verbatim. Only the signal-zero observation is synthetic.
import * as Effect from "effect/Effect"
import { isAlive } from "./HostLiveness.ts"

for (const line of (await Bun.stdin.text()).trim().split("\n")) {
  const row = JSON.parse(line)
  let trace = ""
  const check = isAlive({
    hostId: "host",
    crossHostPolicy: row.lease ? "lease" : "alive",
    samePidPolicy: row.probe ? "probe" : "reclaim",
    signal: (pid, sig) => {
      if (sig !== 0) throw new Error("expected signal zero")
      trace += pid + "\n"
      if (row.answer === "ok") return
      if (row.answer === "string") throw "unclassified"
      if (row.answer === "null") throw null
      throw { code: row.answer }
    }
  })
  const context = row.claimant ? { claimant: row.claimant } : undefined
  const alive = Effect.runSync(check(row.owner, context))
  console.log(JSON.stringify({ alive, trace }))
}
