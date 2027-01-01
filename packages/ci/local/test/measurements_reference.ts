// LocalRecords.checkOf at Smithers ab9230be. No engine, provider or network.
import { resolve } from "node:path"
const root = process.argv[2]
if (!root) throw Error("Expected <path to Smithers packages/ci>")
const { checkOf } = await import(resolve(root, "src/api/LocalRecords.ts"))
const { canonicalDigest: digest } = await import(resolve(root, "src/chain/Math.ts"))
const states = ["passed_fresh", "reused", "skipped", "cancelled", "failed"]
const proof = {id:"proof", verifiedAt:"1970-01-01T00:00:00.000Z", cold:false}
const item = {id:"test", origin:{job:"build",source:"ci.yml"}, units:["library","app"], blocker:null}
const hashes = []
for (const library of states) for (const app of states) for (const n of [0, 1, 2, 3, 4]) {
  const tries = n === 0 ? [] : n === 1 ? ["infra"] : n === 2 ? ["fail","pass"] :
    n === 3 ? ["pass"] : Array(35).fill("fail")
  const rows = [
    {unit:"app", status:app, attempt:"suite-2", tries, failure:"✗".repeat(514)},
    {unit:"unrelated", status:"failed", attempt:"other", tries:["fail"], failure:null},
    {unit:"library", status:library, attempt:"suite-1", tries, failure:"error 1"},
  ]
  hashes.push(digest(checkOf(item, {proof, rows})))
}
console.log(hashes.length, digest(hashes))
