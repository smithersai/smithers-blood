// Run with the installed, pinned Smithers packages/ci/src tree.
// Produces the wire fingerprints used by records_reference_tests.blood.
import assert from "node:assert/strict"
import { resolve } from "node:path"

const src = resolve(process.argv[2])
const local = await import(resolve(src, "api/LocalRecords.ts"))
const chain = await import(resolve(src, "chain/index.ts"))
const control = await import(resolve(src, "factory/CacheControl.ts"))

const oid = "a".repeat(40)
const other = "b".repeat(40)
const hash = "1".repeat(64)
const now = 1700000000000
const init = {tenant:"org", repo:"repo", line:"main", issuers:[]}
const phases = ["probing","auditing","confirming","awaiting_lock","locked","releasing","conflict","blocked"]
const outcomes = ["dropped","rebased","conflict","flake_cleared","repaired_same_oid","textual_conflict"]
const roles = ["midpoint","audit","reproduce","control","minus_suspect","suspect_only","cold","flake"]
const statuses = ["accepted","rejected","no_fix","open","unavailable"]
const signal = {
  epoch: 0, oid, source: "strict_bazel", target: "unit", causeFingerprint: hash,
  decisionId: "decision:main/雪", detail: "observable 🩸 cache lookup",
}
const miss = {...signal, severity:"non_catastrophic", kind:"unexpected_cache_miss"}
const catastrophic = {
  ...signal, severity:"catastrophic", kind:"cas_integrity_mismatch",
  quarantinedKeys: ["not a digest", hash],
}
function incident(i: number, id: string) {
  const slot = i % 8
  return {
    id, trigger:i%3 ? "cache_catastrophic":"failure", phase:phases[slot],
    spine:i%4 ? [oid,other]:[], lo:0, hi:1, fingerprint:null, candidate:null,
    probes:[{index:1, oid:other, role:roles[slot], outcome:["pass","fail","flaky","infra"][i%4],
      fingerprint:i%3 ? "fingerprint/雪":null}],
    awaiting:i%5===1 ? null:{key:"key",index:1,oid:other,role:roles[slot],predicate:"test"},
    captured:other, holding:i%2===0, blamed:i%3 ? []:[other],
    withdrawn:[], blocked:[], outcome:null, intent:null,
  }
}
function fixture(i: number) {
  const initial = chain.initialState(init)
  const scope = chain.scopeOf(initial, "unit")
  const rule = {
    id:"silence", source:"strict_bazel", allowedSeverity:"non_catastrophic", kind:miss.kind,
    targetPattern:"unit", causeFingerprint:hash, obligationScope:scope.obligation, scopeDigest:scope.digest,
    rationale:"benign recurrence", modelDigest:hash, distinctCommitsAtSilence:3, silencedAtOrder:4, silencedAtOid:oid,
  }
  const old = incident(i, "prior")
  const current = incident(i, "open/雪")
  const state = {
    ...initial, epoch:42, held:[{}], incident:i%5 ? current:null,
    closed:i%7===0 ? []:[{id:"prior",trigger:"cache_catastrophic",outcome:outcomes[i%6],blamed:[]}],
    cache:{...initial.cache,
      ledger:[
        {id:"ignored",record:{source:"classifier",actualOutcome:"miss"}},
        {id:"warm",record:{source:"strict_bazel",actualOutcome:"hit"}},
        {id:"ordinary/雪",record:{source:"strict_bazel",actualOutcome:"miss",
          signal:i%2 ? {...miss,notReusedReason:"changed inputs"}:miss}},
        {id:"bad",record:{source:"strict_bazel",actualOutcome:"memo_hit",signal:catastrophic}},
      ],
      silences:i%4===0 ? [rule]:[],
      cases:[{...signal,kind:miss.kind,status:"accepted"},{...signal,kind:miss.kind,status:statuses[i%5]},
        {...signal,kind:miss.kind,target:"other",status:"open"}],
      recurrences:[{judging:true,verdict:null},{judging:true,verdict:"uncertain"}],
    }
  }
  const saved = {incident:{...current,phase:"blocked"},epoch:40,at:now-150}
  const facts = {
    updatedAt:now-100,incidents:[{incident:old,epoch:37,at:now-200},...(i%2 ? [saved]:[])],
    signals:[{id:"bad",at:now + [-86400000,-86399999,0,1][i%4]}],
    silences:i%3===1 ? [{rule,meta:{id:rule.id,silencedAt:now-300,lastSeenAt:now-100,
      expiresAt:null,suppressed:4,status:"active"}}]:[],
  }
  return {facts,state}
}
const rows: string[] = []
for (let i=0; i<48; i++) {
  const {facts,state} = fixture(i)
  const signals = local.signalsOf(state, facts, now)
  const metas = local.silenceMetas(facts, state, now)
  const projection = {
    repairs:local.repairsOf(state, facts),
    signals,
    silences:local.silencesOf(facts, state, now),
    cacheHealth:control.health(state, metas, signals.map((signal: any) => ({
      at:Date.parse(signal.at), severity:signal.severity, disposition:signal.disposition ?? null,
    })), now),
  }
  const observed = {
    updatedAt:now, incidents:local.noteIncident(facts,state,now),
    silences:local.noteSilences(facts,state,now), signals:local.noteSignals(facts,state,now),
  }
  rows.push(chain.canonicalDigest([observed, projection, metas]))
}
console.log("observations", rows.length, chain.canonicalDigest(rows))
console.log("samples", rows[0], rows[1], rows[4])
const {facts,state} = fixture(2)
state.incident = null
state.closed = []
state.cache.ledger = [{
  id:"unsafe/id",record:{source:"strict_bazel",actualOutcome:"miss",
    signal:{...catastrophic, detail:"雪".repeat(620),target:"x".repeat(280),
      quarantinedKeys:Array.from({length:50},(_,i)=>String(i))}},
}]
console.log("clipping",chain.canonicalDigest(local.signalsOf(state,facts,now)))
console.log("scope",chain.scopeOf(chain.initialState(init),"unit").digest)

// None of the three projections can represent a Date beyond TimeClip.
const invalid = fixture(1)
const late = 8640000000000001
invalid.facts.incidents[0].at = late
invalid.facts.silences[0].meta.silencedAt = late
invalid.facts.signals[0].at = late
assert.throws(() => local.repairsOf(invalid.state, invalid.facts), RangeError)
assert.throws(() => local.signalsOf(invalid.state, invalid.facts, now), RangeError)
assert.throws(() => local.silencesOf(invalid.facts, invalid.state, now), RangeError)
console.log("time range refusals", 3)
