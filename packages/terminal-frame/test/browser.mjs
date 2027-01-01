// The browser has no network, page scripts are disabled, and the frame is
// opaque. Inspect its DOM via snapshots without injecting inspector scripts.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { readFileSync, writeFileSync } from "node:fs"
import { pathToFileURL } from "node:url"

const { chromium } = createRequire(import.meta.url)("playwright")
const fixtures = JSON.parse(readFileSync(0, "utf8"))
assert.deepEqual(fixtures.map(f => f.theme), ["light", "dark"])
const browser = await chromium.launch({
  executablePath: process.env.CHROME_BIN || undefined,
  headless: true,
  args: ["--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"],
})

async function documents(session) {
  const {documents, strings} = await session.send("DOMSnapshot.captureSnapshot", {
    computedStyles:["background-color","color"],includeDOMRects:true
  })
  const str = i => strings[i] ?? ""
  return documents.map(({nodes,layout,documentURL}) => {
    const all = nodes.nodeName.map((name,index) => {
      const attrs = new Map()
      const raw = nodes.attributes[index] ?? []
      for(let i=0;i<raw.length;i+=2) attrs.set(str(raw[i]),str(raw[i+1]))
      const cell = layout.nodeIndex.indexOf(index)
      const style = layout.styles[cell] ?? []
      return { name:str(name), attr:name=>attrs.get(name), text:str(nodes.nodeValue[index]),
        background:str(style[0]), color:str(style[1]), bounds:layout.bounds[cell],
        client:layout.clientRects[cell], scroll:layout.scrollRects[cell] }
    })
    for(let i=all.length-1;i>0;i--) {
      const parent = nodes.parentIndex[i]
      if(parent>=0) all[parent].text = all[i].text + all[parent].text
    }
    return {url:str(documentURL),all}
  })
}

const widths = [320,360,390,600,768,1024,1280,1440]
const errors = []
try {
  const ctx = await browser.newContext({
    offline:true,javaScriptEnabled:false,reducedMotion:"reduce",acceptDownloads:false,
  })
  const fixtureURL = pathToFileURL("synthetic.html")
  ctx.on("request", request => { if (request.url() !== fixtureURL.href) errors.push(request.url()) })
  for (const fixture of fixtures) {
    const page = await ctx.newPage()
    page.on("pageerror", e => errors.push(e.message))
    page.on("popup", () => errors.push("unexpected popup"))
    page.on("console", event => { if(event.type()==="error") errors.push(event.text()) })
    writeFileSync(fixtureURL,"<!doctype html><style>body{margin:0;height:340px}</style>"+fixture.frame)
    await page.goto(fixtureURL.href,{timeout:15000})
    const root = await ctx.newCDPSession(page)
    const docs = await documents(root)
    const parent = docs.find(d=>d.url===fixtureURL.href)
    assert.ok(parent)
    const host = parent.all.find(n=>n.attr("data-slot")==="terminal-frame")
    const outer = parent.all.filter(n=>n.name==="IFRAME")
    assert.equal(outer.length,1)
    assert.equal(outer[0].attr("sandbox"),"")
    assert.equal(outer[0].attr("referrerpolicy"),"no-referrer")
    assert.equal(outer[0].attr("title"),'Local "checks" <read only>')
    assert.equal(outer[0].attr("src"),undefined)
    assert.equal(page.frames().length,2)
    const target = docs.some(d=>d.url==="about:srcdoc") ? root : await ctx.newCDPSession(page.frames()[1])
    const content = async () => {
      const sheet = (await documents(target)).find(d=>d.url==="about:srcdoc")
      assert.ok(sheet,"No frame in DOM snapshot")
      return sheet.all
    }
    const all = await content()
    const log = all.find(n=>n.attr("data-smithers-terminal")!==undefined)
    assert.equal(log.attr("tabindex"),"0")
    assert.equal(log.attr("role"),fixture.theme==="dark"?"log":"region")
    assert.equal(log.attr("aria-live"),fixture.theme==="dark"?"polite":"off")
    assert.equal(log.attr("aria-label"),'Local "checks" <read only>')
    assert.equal(all.find(n=>n.name==="HTML").attr("data-theme"),fixture.theme)
    const bg = all.find(n=>n.name==="BODY").background
    assert.equal(bg,host.background)
    assert.ok(bg.startsWith("rgb("))
    assert.equal(all.find(n=>n.attr("class")==="xterm").text,fixture.visible)
    assert.ok(fixture.visible.startsWith("Passed  26 checks\n界é 🧭  typed output\n"))
    assert.ok(fixture.visible.includes("</div><img alt='sample'>"))
    assert.ok(!fixture.frame.includes("PRIVATE") && !fixture.frame.includes("hidden.test"))
    const forbidden = new Set(["SCRIPT","IMG","BUTTON","A","IFRAME","FORM","INPUT","TEXTAREA","CANVAS","OBJECT","LINK"])
    assert.ok(!all.some(n=>forbidden.has(n.name) || n.attr("contenteditable")!==undefined))
    const policy = all.find(n=>n.attr("http-equiv")==="Content-Security-Policy").attr("content")
    assert.match(policy,/default-src 'none'/)
    assert.match(policy,/script-src 'none'/)
    assert.match(policy,/form-action 'none'/)
    assert.equal(all.find(n=>n.attr("data-terminal-label")!==undefined).text,"https://example.test/guide")
    assert.equal(all.find(n=>n.name==="SPAN" && n.text==="typed output").color,"rgb(20, 110, 225)")
    for (const width of widths) {
      await page.setViewportSize({width,height:480})
      const deadline = Date.now()+5000
      let pane
      do {
        pane = (await content()).find(n=>n.attr("data-smithers-terminal")!==undefined)
        if(pane.bounds[2]===width-16) break
        await new Promise(resolve=>setTimeout(resolve,20))
      } while(Date.now()<deadline)
      assert.equal(pane.bounds[2],width-16)
      assert.equal(pane.bounds[3],324)
      assert.ok(pane.scroll[2] <= pane.client[2]+1, JSON.stringify({width,pane}))
      if (width===320 || width===1280) {
        const capture = await root.send("Page.captureScreenshot",{format:"png"})
        assert.ok(capture.data.length>3000)
      }
    }
    await page.mouse.click(45,74)
    await page.keyboard.press("k")
    assert.equal((await content()).find(n=>n.attr("class")==="xterm").text,fixture.visible)
    assert.equal(page.frames().length,2)
    assert.equal(page.frames()[1].url(),"about:srcdoc")
    console.log("Checked",fixture.theme,widths.length,"viewports")
    await page.close()
  }
  assert.deepEqual(errors, [])
  console.log("Read-only previews passed with zero external requests or page errors.")
} catch (error) {
  console.error(error.message)
  throw error
} finally {
  await browser.close()
}
