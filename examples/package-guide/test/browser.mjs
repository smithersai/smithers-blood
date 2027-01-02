// Run offline with a local Playwright installation and Chromium.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { readFile } from "node:fs/promises"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const require = createRequire(import.meta.url)
const { chromium } = require("playwright")
const [report, index] = process.argv.slice(2)
const expected = JSON.parse(await readFile(index, "utf8"))
const browser = await chromium.launch({
  executablePath: process.env.CHROME_BIN || undefined,
  headless: true,
  args: ["--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"],
})
try {
  const ctx = await browser.newContext({ offline: true, acceptDownloads: true, reducedMotion: "reduce" })
  const page = await ctx.newPage()
  page.setDefaultTimeout(8000)
  const errors = []
  page.on("pageerror", error => errors.push(error.message))
  page.on("request", request => {
    if (!/^(file|data|blob):/.test(request.url())) errors.push(request.url())
  })
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()) })
  await page.goto(pathToFileURL(resolve(report)).href)
  await page.evaluate(() => document.fonts.ready)
  const text = selector => page.locator(selector).textContent()
  const click = selector => page.locator(selector).click()
  const fill = input => page.locator("#search").fill(input)
  const named = (parent, label) => page.locator(parent+" button").filter({hasText: label}).first().click()
  assert.deepEqual(JSON.parse(await text("#index")), expected)
  const unmatched = expected.upstream.filter(u=>!u.member).length
  assert.equal(await text("#head h2"), "flows")
  assert.equal(Number(await text("#count")), expected.packages.length + unmatched)
  const widths=[320,342,360,375,390,412,430,480,536,600,601,680,768,820,849,850,851,930,1024,1152,1280,1440,1700]
  async function size(width) {
    const bad = await page.evaluate(() => {
      const offenders = Array.from(document.querySelectorAll("body, .work, #detail, #head, .toolbar, #groups, #tabs, pre, .row, .chips, .chips code"))
        .filter(e=>e.offsetWidth && e.scrollWidth>e.clientWidth+1)
        .map(e=>e.id||e.className||e.tagName)
      return offenders
    })
    assert.deepEqual(bad,[],String(width)+": "+JSON.stringify(bad.slice(0,4)))
  }
  for(const width of widths){
    await page.setViewportSize({width,height:860})
    await size(width)
    await click("#missing")
    assert.equal(Number(await text("#count")),unmatched)
    assert.equal(await page.locator("pre").count(),0)
    if (!unmatched) {
      assert.ok(await page.locator("#empty").isVisible())
      assert.match(await text("#empty"), /Every Smithers package/)
      assert.equal(await page.locator("#detail button, #head a").count(),0)
    } else {
      assert.ok(await page.locator("#detail").isVisible())
    }
    await size(width)
    await click("#reset")
  }
  await named("#groups","Workflows")
  assert.equal(await text("#count"),"29")
  await named("#filter","Effects")
  for(const sig of await page.locator("pre").allTextContents()) assert.match(sig,/^(?:pub )?(?:shareable )?(service|layer) /)
  await named("#tabs","Dependencies")
  await named("#items","engine")
  assert.equal(await text("#head h2"),"engine")
  await named("#tabs","Dependencies")
  await page.locator("#items").getByText("flows",{exact:true}).first().click()
  assert.equal(await text("#head h2"),"flows")
  await named("#tabs","TS paths")
  const paths = expected.upstream.find(p=>p.name==="@smthrs/flows")
  assert.deepEqual(paths.excluded,["./*/index","./NodeRuntime","./SandboxedFlow","./internal/*"])
  assert.deepEqual(await page.locator("#items .excluded code").allTextContents(),paths.excluded)
  assert.deepEqual((await page.locator("#items .chips:not(.excluded) code").allTextContents()).sort(),
    paths.exports.filter(key=>!paths.excluded.includes(key)))
  assert.ok((await text("#items")).includes("./Runtime"))
  await fill("./SandboxedFlow")
  assert.deepEqual(await page.locator("#items code").allTextContents(),["./SandboxedFlow"])
  assert.ok((await text("#items")).includes("Excluded paths · 1"))
  await fill("")
  await named("#tabs","Tests")
  assert.equal(await page.locator(".entry").count(),expected.packages.find(p=>p.name==="flows").tests.length)
  await named("#groups","Agent")
  assert.equal(await text("#count"),"17")
  await click("#reset")
  await page.keyboard.press("/")
  assert.equal(await page.evaluate(()=>document.activeElement.id),"search")
  await page.keyboard.type("flows.runtime.answer")
  assert.equal(await page.locator("pre").count(),1)
  assert.match(await text("pre"),/flows\.Runtime\.answer/)
  await page.keyboard.press("Escape")
  assert.equal(await page.locator("#search").inputValue(),"")
  await fill("smithers.sqlite.check(")
  assert.equal(await text("#head h2"),"database")
  if (await page.locator('#filter button').filter({hasText:"Implicit"}).count()){
    await named("#filter","Implicit")
    assert.match(await text("#items"),/explicit pub/)
  }
  await fill("<div>no such symbol")
  assert.ok(await page.locator("#empty").isVisible())
  assert.equal(await page.locator("#detail pre, #detail button, #head a").count(),0)
  assert.match(await text("#empty"), /No packages found/)
  await click("#empty button")
  assert.equal(await text("#head h2"),"flows")
  await fill("search pages partition every visible match")
  assert.equal(await text("#head h2"),"ci.search")
  assert.equal(await page.locator("#tabs [aria-pressed=true]").getAttribute("data-tab"),"Tests")
  await click("#reset")
  await page.setViewportSize({width:375,height:813})
  await page.selectOption("#jump","smithers-std")
  assert.match(await text("#head"),/@smthrs\/std/)
  await named("#tabs","Dependencies")
  assert.match(await text("#items"),/ci.search/)
  await named("#items","ci.search")
  assert.equal(await text("#head h2"),"ci.search")
  await size(375)
  await click("#reset")
  await page.setViewportSize({width:320,height:860})
  const totals=[0,0,0,0]
  for (const upstream of expected.upstream) {
    if(!upstream.member)continue
    await page.selectOption("#jump",upstream.member)
    await named("#tabs","TS paths")
    const groups=await page.locator("#items .chips").evaluateAll(nodes=>nodes.map(n=>
      Array.from(n.querySelectorAll("code"),code=>code.textContent)))
    const classified=[[],[],[],[]]
    for (const key of upstream.exports) {
      const index=upstream.excluded.includes(key)?3:key==="./package.json"?2:key.includes("*")?1:0
      classified[index].push(key)
      totals[index]++
    }
    assert.deepEqual(groups,classified.filter(group=>group.length),upstream.name)
    if(!upstream.exports.length)assert.match(await text("#items"),/no export map/)
    await size(320)
  }
  if(!unmatched)assert.deepEqual(totals,[1056,5,66,184])
  const download = page.waitForEvent("download",{timeout:30000})
  await click("#save")
  const saved = await download
  const json=await readFile(await saved.path(),"utf8")
  assert.equal(json,JSON.stringify(expected,null,2)+"\n")
  assert.deepEqual(JSON.parse(json),expected)
  assert.deepEqual(errors,[])
  console.log("Verified", widths.length, "widths, package navigation, API and test search, filters, keyboard and exact offline JSON export")
} finally {
  await browser.close()
}
