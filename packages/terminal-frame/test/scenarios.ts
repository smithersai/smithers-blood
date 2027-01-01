// All inputs are synthetic. No renderer, browser API, process or transport
// participates in these reference decisions.
const messages = [], initial = [], labels = [], buffers = [], themes = []
const methods = ["input","resize","key","link","focus","options","output","initialize"]
function message(method, params) {
  const wire = { jsonrpc:"2.0", method:"terminal/"+method, params }
  messages.push({input:JSON.stringify(wire),expected:decodeFrameMessage(wire) ?? null})
}
for (const key of ["k","K","K","x","Escape","kk","",null]) {
  for (let i=0;i<16;i++) message("key", {
    key, metaKey:!!(i&1), ctrlKey:!!(i&2), altKey:!!(i&4), shiftKey:!!(i&8)
  })
}
for (const field of ["rows","cols"]) {
  for (const n of [0,1,-1,1.5,24,80,65535,65536,1e80,"80",null,true,[],{}]) {
    message("resize",{cols:80,rows:24,[field]:n})
  }
}
for (const data of [1,"","a\nb","é 🧭",null,{},false]) message("input",{data})
for (const method of methods) {
  for (const params of [{},[],null,{what:"no"}]) message(method,params)
}
const prefix = "https://example.test/"
const exact = prefix + "x".repeat(maxUrlLength - prefix.length-2) + "🧭"
for (const url of ["http://x.test", "HTTPS://EXAMPLE.test/A",exact,exact+"x",null,"a",
  "tel:123","file:///fixture","relative/path","data:text/plain,inert","http://","https://example.test:8090/x",
  "http://[::1]:8080/path","https://example.test:65536/",prefix+"?name=🍐#docs"]) message("link",{url})
const handshake = {jsonrpc:"2.0",id:initializeId,method:"terminal/initialize",params:{nonce:"match"}}
for (const patch of [{},{id:3},{id:null},{id:"other"},{jsonrpc:2},{jsonrpc:"1.0"},{params:null},
  {params:{nonce:"no"}},{params:{}},{params:{nonce:"match",extra:true}},{method:"initialize"}]) {
  const value = {...handshake,...patch}
  initial.push({input:JSON.stringify(value),expected:acceptsInitialize(value,"match")})
}
for (const head of ["", "🍎 prefix ", "👩‍💻　", "先 é(", "1 ", "((["]) {
  for (const tail of ["","!", ".)]}", "?)", " (https://x.test/a).", "　https://x.test/b",
    " \"https://example.test/c\"", "https://x.test/", " & tail", "!)".repeat(30)]) {
    const input = head+"https://example.test/x_(one)/[two]/{three}"+tail
    labels.push({input,expected:linksIn(input)})
  }
}
for (const input of [exact,exact+"x", "https://x.test/a_(b_(c))!", "(https://x.test/path)".repeat(9),
  "one HTTP://EXAMPLE.TEST/A, https://example.test/a?b=1&c=d!", "https://x.test/αβ#γ  https://x.test/αβ#γ",
  "http://x.test/😀é and https://q.test/a_[b].", "界 http://x.test/界", "missing", "xhttps://x.test ",
  "https://example.test/a_(b)/[c]/{d}" + ".)]}".repeat(2500)]) {
  labels.push({input,expected:linksIn(input)})
}
// A tiny fixed-width buffer supplies only the public cell operations that
// the pinned runtime consumes. Its known glyphs have explicit widths.
// Wrapping and the candidate transcript are computed independently.
function bufferFor(text, cols) {
  let line = [], rows = [{wrapped:false, cells:line}]
  const start = wrapped => { line = []; rows.push({wrapped,cells:line}) }
  const blank = () => ({text:"",width:1})
  for (const c of text) {
    if (c==="\n") {start(false); continue}
    if (c==="\u0301") {line.at(-1).text += c; continue}
    const width = c === "界" ? 2 : 1
    if (line.length + width > cols) start(true)
    line.push({text:c,width})
    if (width === 2) line.push({text:"",width:0})
  }
  return rows.map(({wrapped,cells}) => {
    while(cells.length < cols) cells.push(blank())
    return {
      length:cols, isWrapped:wrapped,
      getCell(i) {
        const item = cells[i]
        if (!item) return
        return {getChars:()=>item.text,getWidth:()=>item.width}
      },
      translateToString(trim, from=0, to=cols) {
        const raw = cells.slice(from,to).map(item=>item.width===0?"":item.text||" ").join("")
        return trim?raw.trimEnd():raw
      }
    }
  })
}
function add(text, cols, targets) {
  const rows = bufferFor(text,cols)
  const reader = onBuffer(rows)
  const hits = rows.map((_,i)=>reader.hits(i+1))
  const clicks = []
  for (const [range,url,trusted] of targets) {
    clicks.push({input:{range,url,trusted},expected:reader.click(trusted,url,range)})
  }
  buffers.push({input:{text,cols,clicks:clicks.map(row=>row.input)},expected:{hits,clicks:clicks.map(row=>row.expected)}})
}
for (const cols of [8,13,15,20,24,39,40,41,60,80,128]) {
  for (const text of [
    "http://p.test\nhttp://x.test/ 界 https://t.test/foo\nhttp://q.test/",
    "界 "+prefix+"a".repeat(20)+"界e\u0301😀 http://x.test/界",
    prefix+"a".repeat(18)+"界/tail",
    prefix+"a".repeat(18)+" 界/tail",
    ("https://x.test/ ").repeat(5),
    "😀 "+prefix+"x_(a)"+".\nline",
  ]) add(text,cols,[])
}
const sample = "see https://one.test/path and prose"
for (const cols of [12,16,20,24,40]) {
  const range = {start:{x:5,y:1},end:{x:8,y:1}}
  const beside = {start:{x:1,y:1},end:{x:3,y:1}}
  const tests = []
  for (const url of ["https://one.test/a","https://ONE.test:443/","https://one.test:8080/",
    "https://another.test/","http://one.test/","file:///fixture"]) {
    tests.push([range,url,true],[range,url,false],[beside,url,true])
  }
  add(sample,cols,tests)
}
add(prefix+"x".repeat(maxUrlLength+1),80,[
  [{start:{x:1,y:2},end:{x:12,y:2}},"https://another.test/",true],
  [{start:{x:1,y:2},end:{x:12,y:2}},"https://example.test/",true],
])
for (const theme of ["dark","light"]) for (const screenReaderMode of [true,false]) {
  themes.push({input:{theme,screenReaderMode},expected:{jsonrpc:"2.0",id:initializeId,
    result:{theme,screenReaderMode,readOnly:true,colors:paper.terminal[theme]}}})
}
console.log(JSON.stringify({messages,initial,labels,buffers,themes,css:terminalFrameCss}))
