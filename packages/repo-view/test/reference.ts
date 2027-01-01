// Run only the DOM-free source from the pinned checkout. Inputs below are
// strings, including filenames that can never become imports or commands.
import { createHash } from "node:crypto"
import { readFileSync, writeFileSync } from "node:fs"
import assert from "node:assert/strict"
import * as paths from "./packages/smithers/ui/repo-view/src/paths.ts"
import * as symbols from "./packages/smithers/ui/repo-view/src/symbols.ts"
import * as policy from "./packages/smithers/ui/repo-view/src/linkPolicy.ts"
import * as ui from "./packages/smithers/ui/src/diff-paginate.ts"
function part(file: string, start: string, end: string) {
  const source = readFileSync("./packages/smithers/ui/repo-view/src/" + file + ".tsx", "utf8")
  const i = source.indexOf(start), j = source.indexOf(end, i)
  assert.ok(i >= 0 && j > i)
  return source.slice(i, j)
}
writeFileSync("pinned.ts", [
  'import { processPatch } from "./pierre/dist/utils/parsePatchFiles.js"',
  'import { getFiletypeFromFileName, setCustomExtension } from "./pierre/dist/utils/getFiletypeFromFileName.js"',
  'import { decodeGitPath } from "./packages/smithers/ui/src/diff-paginate.ts"',
  'for (const key of ["vibe","effeck"]) setCustomExtension(key,"vibe")',
  part("PierreDiffView", "export function diffStyleForLayout", "export type PierreDiffViewProps"),
  part("CodeFileView", "export function languageForFile", "export interface CodeTokenPosition"),
  part("CodeEditor", "function restoredBreaks(", "const editorAttributes"),
  "export { fileText, peerChanges }",
].join("\n"))
const view = await import("./pinned.ts")
function check(name: string, value: unknown) {
  const raw = JSON.stringify(value)
  console.log(name, createHash("sha256").update(raw).digest("hex"), Buffer.byteLength(raw))
  if (process.argv[2] === name) console.error(raw)
}

const files = ["z","src/q","a","A","dir/file","src/T","src/test","src/a/1.ts","src/.notes","z","dir/z/a","README.md","a+","a-","a_"]
const folders = ["empty","other/nested","dir/tmp","src/docs"]
check("order", paths.treeOrder(files))
check("entries", ["","src","dir","other","missing"].map(d => paths.directoryEntries(files, d, folders)))
const links = ["","?q","#here","//x","http://x","mailto:a","/","../src","../empty","./read%20me.md?foo#bar",
  "bad%ff", "%00","%2F", "%2e%2e/%2e%2e","dir/","../src/a/../T","50%","caf%C3%A9","../x/#1","a//b", "C:\\x"]
check("links", links.map(href => paths.resolveLink("dir/a", href, files, folders)))
check("policy", [...links, " \r\nHTTPS://x", "java\tscript:x","\\//x", "\\\\x", "foo#x:y", "mailto:a:b", ":foo", "x?foo:y"].flatMap(
  url => [policy.navigableLink(url),policy.safeHtmlUrl(url, "src")]))
check("sizes", [0,1,1023,1024,1536,9999,1048575,1048576,1572864,12345678].map(paths.formatBytes))
check("language", ["", "thing.blood", "x.effeck", "flow.vibe", "web/a.tsx", "worker/main.ts", "a.component.ts",
  "a.component.html", "x.y.component.ts", "libs\\Dockerfile", "CODEOWNERS", ".github/workflows/x.yml", "a.yaml",
  "a.ps1", "A.MD", "README.md", "readme.mdx", ".gitignore", "f.h", "package.json","a.zig"].map(view.languageForFile))
check("identifier", ["","a","_","@@","a$","$0","1a","6","var","abstract","_", "true", "type", "return", "select", "λ", "x.y"].map(symbols.isSymbolText))
const tokens = [{line:3,column:11,text:"far"},{line:3,column:5,text:"near"},{line:2,column:8,text:"mid"},{line:7,column:8,text:"last"}]
const moves = []
for (let line = 0; line < 9; line++) for (let column = 0; column < 13; column++) for (const key of symbols.CURSOR_KEYS)
  moves.push(symbols.moveCursor(tokens, line === 0 ? undefined : {line,column}, key, column))
check("cursor", moves)

const patch = (name: string) => "diff --git a/"+name+" b/"+name+"\n--- a/"+name+"\n+++ b/"+name+"\n@@ -1 +1 @@\n-old\n+new\n"
const renamed = "diff --git a/name.ts b/a/new.ts\nsimilarity index 100%\nrename from name.ts\nrename to a/new.ts\n"
const cafe = 'diff --git "a/caf\\303\\251.ts" "b/caf\\303\\251.ts"\n--- "a/caf\\303\\251.ts"\n+++ "b/caf\\303\\251.ts"\n@@ -1 +1 @@\n-old\n+new\n'
const spaced = "diff --git a/test.ts  b/test.ts \n--- a/test.ts \t\n+++ b/test.ts \t\n@@ -1 +1 @@\n--- a/test.ts \t\n+++ b/test.ts \t\n"
const broken = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,3 +1,3 @@\n-a\n"
const joined = patch("name.ts")+renamed+patch("a/name.ts")+patch("name.ts")+cafe+spaced
const ids = (text: string, path?: string) => view.patchToCodeViewItems(text,path).map((item: any)=>item.id)
check("ids", ["","name.ts","b/name.ts","missing","a/name.ts","b/a/name.ts","a/new.ts","new.ts","caf\\303\\251.ts",
  "café.ts", '"b/caf\\303\\251.ts"', "test.ts ", "test.ts"].map(path => ids(joined,path))
  .concat([ids(renamed, "name.ts"),ids(broken),ids(""),ids("nonsense")]))
check("normalized", ["a/a/q",'\"b/caf\\303\\251.ts\"',"b/caf\\303\\251.ts","a/line\\nbreak","a/foo\\q","b/one two","\"a/\\\"quote\\\"\""].map(view.normalizeDiffPath))
check("files", [patch("a/name.ts"),renamed,cafe,spaced,broken,
  "diff --git a/img b/img\nnew file mode 100644\nBinary files /dev/null and b/img differ\n",
  "--- a/file\n+++ /dev/null\n@@ -4,2 +3,0 @@\n-x\n-y\n\\ No newline at end of file\n",
  "--- /dev/null\r\n+++ b/z\r\n@@ -0,0 +1,1 @@\r\n+X\r\n",
  "--- a/no\n+++ b/no\n@@ -bad +1 @@\n-x\n+y\n",
  "--- a/a\n+++ b/a\n@@ -2,3 +5,3 @@ head\n x\n-a\n+b\n\n@@ -10 +13 @@\n same\n",
].map(text => ui.parseUnifiedFile(text)))

const endings = ["", "\r\n", "a\nb\rc", "a\r\nb\nc\r", "\rX\n", "😀x\r\ny\nβ"]
const offsets = []
const edits = []
for (const base of endings) {
  const doc = view.fileText(base), end = doc.inEditor(base.length)
  for (let i = 0; i <= base.length; i++) offsets.push(doc.inEditor(i))
  for (let i = 0; i <= end; i++) offsets.push(doc.inFile(i))
  for (const insert of ["", "A\nB", "\n", "😀"]) for (let i = 0; i <= end; i++) {
    if (base.startsWith("😀") && i === 1) continue
    const to = i === 0 && base.startsWith("😀") ? 2 : Math.min(i+1,end)
    const value = doc.apply({effects:[], changes:{iterChanges(cb: Function) {
      cb(i,to,0,0,{length:insert.length,sliceString:(a:number,b:number,sep:string)=>insert.slice(a,b).replaceAll("\n",sep)})
    }}})
    edits.push(value)
  }
}
check("offsets", offsets)
check("edits", edits)
const peers = ["", "a", "ab", "abc", "aAa bbb ccc dDd", "xxx bbb ccc yyy", "head middle tail", "HEAD middle TAIL", "a\nb\nc", "AAAAbbbbAAAA"]
const changes = []
for (const a of peers) for (const b of peers) for (const position of [0, 2, 7, 13]) {
  const at = Math.min(position, a.length)
  changes.push(view.peerChanges(a,b,{anchor:at,head:at}))
}
check("peers", changes)

// Pierre retains raw names on plain unified patches and rejects changed
// rows beyond either side of the declared range.
const plain = "--- a/x\n+++ b/x\n"
const header = "diff --git a/x b/x\n"+plain
const row = "@@ -1 +1 @@\n-a\n+b\n"
const copy = "diff --git a/x b/y\nsimilarity index 100%\ncopy from x\ncopy to y\n"
check("strict", [
  plain,plain+row,plain+row+plain+row,"junk\n"+plain+row,plain+"@@ -1 +1 @@\n--- a/y\n+++ b/y\n",
  "--- /dev/null\n+++ b/x\n@@ -0,0 +1,1 @@\n+x\n","--- a/x\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n",
  header,header+row,header+row+"+more\n",header+row+"@@ -xx\n",header+"@@ -1 +1 @@\n-a\n-a\n+b\n",
  header+"@@ -1 +1 @@\n+a\n+b\n",header+"@@ -1 +1 @@\n-b\n",header+"@@ -1 +1 @@\n \n",header+"@@ -1 +1 @@\n\n",
  header+"@@ -0,0 +0,0 @@\n",header+row+"\\ No newline at end of file\n",header+row+"unrelated\n",
].map(text=>ids(text)).concat([ids(copy,"x"), ids(plain+row,"a/x"),ids(plain+row,"x")]))
