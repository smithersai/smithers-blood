// Test-only generator. Run against ab9230be5 with reference.sh.
import { rows } from "./packages/smithers/migrate/src/Mapping.ts"
import * as Constructs from "./packages/smithers/migrate/src/Constructs.ts"

const entries = rows.map(r => [
  r.construct, Constructs.byName(r.construct)?.kind ?? "", r.class, r.target ?? "", r.targetModule ?? "", r.rule
])
const groups = new Map<string, string[]>()
for (const [key, path] of Constructs.subpathOf) {
  if (/\s/.test(key)) throw Error(key)
  groups.set(path, [...(groups.get(path) ?? []), key])
}
console.log("namespace smithers.migrate;\n")
console.log("// Generated with test/catalog.ts from Smithers ab9230be5, Constructs.ts and Mapping.ts.")
console.log("// The rules are historical descriptions. This module does not emit or execute rewrite code.")
for (const [name, lines] of [
  ["catalog_rows", entries],
  ["catalog_imports", [...groups].map(([path, names]) => [path, names.join(" ")])]
] as const) {
  if (lines.flat().some(s => /[\r\n\t]|"###/.test(s))) throw Error("unrepresentable catalog entry")
  console.log("priv fn " + name + '() -> str {\n    r###"' + lines.map(row => row.join("\t")).join("\n") + '"###\n}' + (name === 'catalog_rows' ? '\n' : ''))
}
