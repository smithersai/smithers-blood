import {execFileSync} from "node:child_process"
import assert from "node:assert/strict"
import * as css from "./ui-css/src/index.ts"

const statuses = ["", " ", "unregistered", "toString", "constructor", "__proto__", "warn", "run", "bad",
  "MISSING_TESTS", "pending", "WAITING_ON_TEAM", "a--b-", "-c", "UNDEFINED", "ßtraße-élan", "x-雪", "İstanbul"]
for (const key of Object.keys(css.statusColors)) {
  statuses.push(key, key.toUpperCase(), "  " + key.replaceAll("-","_") + "\u2029", "\ufeff" + key + "\t")
}
let seed = 839813
const draw = n => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return seed % n
}
const groups = [
  [], [null], [true], [false, "box", null, 1.25, "box"],
  ["x", {"2":true, "0":true, "z":[], "busy":0, "idle":{}, "":true}, "y"],
  ["🔴", [0, "a  b", [-10, {"dog":"yes"}]]],
]
const leaf = [1, 0, -34, "", null, " ", "sui-label", "hidden", false, true, "λ", 1e-7, 1e20, 1e22, -3.14159]
function sample(depth) {
  if (depth === 0 || draw(4) === 1) return leaf[draw(leaf.length)]
  if (draw(5) <= 2) return Array.from({length:draw(5)}, () => sample(depth - 1))
  const keys = ["02", "1", "0", "x", "", "x y", "λ", "here", "4294967294", "4294967295"]
  return Object.fromEntries(Array.from({length:draw(6)}, () => [keys[draw(keys.length)], sample(depth - 1)]))
}
for (let i=0;i<1000;i++) {
  const s = statuses[draw(statuses.length)]
  statuses.push(s.slice(0,25) + ["-", "_", "--", " "][draw(4)] + statuses[draw(statuses.length)].slice(0,17))
  groups.push([sample(2), sample(4), sample(1)])
}
const data = JSON.parse(execFileSync(process.argv[2], [], {
  input: JSON.stringify({statuses,groups}), timeout:60000, maxBuffer:4 << 20,
}))
const expected = Object.keys(css).filter(k => k !== "module.exports" && typeof css[k] !== "function").sort()
const actual = {...data.snapshot, LOADING_DELAY_MS:data.delay, tokens:data.tokens}
assert.deepEqual(Object.keys(actual).sort(), expected)
// Compare the entries of the source's null-prototype table to the
// Blood map's wire representation. No JavaScript prototype crosses JSON.
for (const key of expected) {
  if (key === "statusColors") {
    assert.deepEqual(Object.entries(actual[key]).sort(), Object.entries(css[key]).sort())
  } else assert.deepEqual(actual[key],css[key],key)
}
assert.equal(data.snapshot.uiCss,css.smithersUiCss())
assert.equal(data.states.length,statuses.length)
assert.equal(data.classes.length,groups.length)
for (const [i,s] of statuses.entries()) {
  assert.deepEqual(data.states[i],{key:css.normalizeStatus(s),label:css.formatStatus(s),tone:css.statusClass(s),
    known:css.hasStatusTone(s),color:css.statusColor(s),terminal:css.isTerminalRunStatus(s)},JSON.stringify(s))
}
for (const [i,args] of groups.entries()) assert.equal(data.classes[i],css.cn(...args),"group "+i)
console.log('Matched',expected.length,'static exports,',Buffer.byteLength(css.uiCss),'CSS bytes,',
  statuses.length,'status records,',groups.length,'class compositions')
