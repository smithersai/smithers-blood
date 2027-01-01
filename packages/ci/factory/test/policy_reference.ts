// Reproduce the wire digests in the pure Blood tests. Run this against
// the same Smithers source tree used by compare.ts, without a network.
import { createHash } from "node:crypto"
import { join, resolve } from "node:path"

const root = resolve(process.argv[2])
const audit = await import(join(root, "factory/AuditClock.ts"))
const settlement = await import(join(root, "factory/Settlement.ts"))
const { distinctChanges } = await import(join(root, "factory/Training.ts"))

function report(name: string, rows: unknown[]) {
  const digest = createHash("sha256").update(JSON.stringify(rows)).digest("hex")
  console.log(name, rows.length, digest)
}

const audits = Array.from({ length: 28 }, (_, i) => {
  const clock = audit.startClock(`line-${i}`, 1 + i * 13 % 168, 1700000000000 + i)
  const due = audit.dueTime(clock)
  const oid = `c${i % 10}`
  const start = audit.tick(clock, due + i, { oid, proof: `proof-${oid}` })
  const reads: Record<string, number> = {}
  for (const [j, layer] of audit.COLD_LAYERS.entries()) {
    if (i % 4 === 1 && j === i % 7) continue
    reads[layer] = i % 4 === 2 && j === i % 7 ? 2 : 0
  }
  const history = Array.from({ length: 8 }, (_, k) => ({
    oid: `c${k}`, independent: (i + k) % 3 !== 0, tainted: (i + k) % 4 === 0,
  }))
  const finished = audit.finish(audit.reconfigure(start.clock, 6), {
    key: start.started.key, at: due + 100, passed: i % 4 === 3, reads, history,
  })
  return [start, audit.holdsSettlement(clock, due - 1), audit.holdsSettlement(clock, due),
    finished, audit.untaintedAnchor(history, oid)]
})
report("audit", audits)

const settlements = Array.from({ length: 1 << 13 }, (_, mask) => {
  const has = (bit: number) => Boolean(mask & (1 << bit))
  const actual = has(8) ? "tip" : "base"
  return settlement.decide({
    preference: has(2) ? "paused" : "safe",
    connected: !has(0), accessOk: !has(3), actual,
    proof: has(5) ? null : { id: "proof", oid: "tip", epoch: has(7) ? 3 : 2, revoked: has(6) },
    epoch: 2, descends: !has(12), auditCurrent: !has(9), reviewsSatisfied: !has(10),
    mintsNewSha: has(11), recovering: has(4), disputed: has(1) ? "bad" : null,
  })
})
report("settlement", settlements)

const identifiers = ["A", "a", "雪🩸", "e\u0301", "é", "🛠️", "__proto__", "constructor"]
const frontiers = Array.from({ length: 64 }, (_, seed) => {
  const input = Array.from({ length: seed }, (_, i) => {
    const change = identifiers[(i * 5 + seed) % identifiers.length]
    const peak = (i * 97 + seed * 3) % 5
    const failedUnitRiskPpm = (seed + i) % 17 === 0 ? [] : [peak, i % (peak + 1)]
    return { change, failedUnitRiskPpm }
  })
  return distinctChanges(input)
})
report("training", frontiers)
