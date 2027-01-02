// Run with local Node and a preinstalled Playwright browser. No fetches.
import assert from "node:assert/strict"
import { readFile } from "node:fs/promises"
import { createRequire } from "node:module"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"
import { execFileSync } from "node:child_process"

const require = createRequire(import.meta.url)
const { chromium } = require("playwright")
const [program, report] = process.argv.slice(2)
if (!program || !report) throw Error("Supply the program and HTML report")
const browser = await chromium.launch({
  executablePath: process.env.CHROME_BIN || undefined,
  headless: true, args: ["--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"],
})
try {
  const ctx = await browser.newContext({ offline: true, acceptDownloads: true, reducedMotion: "reduce" })
  const page = await ctx.newPage()
  const errors = []
  page.setDefaultTimeout(6000)
  page.on("pageerror", error => errors.push(error.message))
  page.on("request", request => {
    if (!/^(file|data|blob):/.test(request.url())) errors.push(request.url())
  })
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()) })
  await page.goto(pathToFileURL(resolve(report)).href)
  await page.evaluate(() => document.fonts.ready)
  const text = selector => page.locator(selector).textContent()
  const click = selector => page.locator(selector).click()
  const snapshot = JSON.parse(await text("#data"))
  assert.equal(await text("#baseCount"), "22/31")
  assert.equal(await text("#headCount"), "31/31")
  assert.equal(await page.locator("#cases button").count(), 9)
  assert.equal(await page.locator("#map button").count(), 31)
  assert.equal(await page.locator("#map .miss").count(), 9)
  assert.equal(await page.locator(".loss").count(), 4)
  assert.match(await text("#content"), /input.media\[0\].url/)
  const widths = [1440,1280,1091,1090,1024,931,930,800,781,780,768,680,561,560,512,480,430,390,375,361,360,320]
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 })
    await click("#details")
    assert.match(await text("#detailsBody"), new RegExp(snapshot.before.candidate))
    await page.keyboard.press("Escape")
    assert.equal(await page.locator("dialog").isVisible(),false)
    for(const mode of ["response", "request", "changes"]) {
      await click('[data-mode="'+mode+'"]')
      const spill = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
        ".hero,.top,.intro,.chart,.tracks,.left,article,.mode,.note,#map,#filters,#content,td,pre"
      )].filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.id || el.className || el.localName))
      assert.deepEqual(spill, [], "overflow at "+width+" in "+mode+" "+spill.join())
    }
  }
  await click("#details")
  const close = page.getByRole("button", { name: "Close", exact: true })
  await close.focus()
  await page.keyboard.press("Enter")
  assert.equal(await page.locator("dialog").isVisible(), false, "Close must work from the keyboard")
  assert.equal(await page.evaluate(() => document.activeElement.id), "details")
  assert.equal(await page.locator("#close").count(), 1)
  assert.equal(await page.locator("button#close use").evaluate(el => document.getElementById(el.getAttribute("href").slice(1))?.localName), "symbol")
  await click('[data-filter="Unchanged"]')
  assert.equal(await page.locator("#cases button").count(),22)
  await click('[data-filter="All"]')
  assert.equal(await page.locator("#cases button").count(),31)
  await page.locator('#map button[tabindex="0"]').focus()
  await page.keyboard.press("Home")
  for(let i=0; i<31; i++) {
    const row = snapshot.cases[i]
    assert.equal(await text("#status"), snapshot.before.mismatches.includes(row.name) ? "Fixed" : "Unchanged")
    assert.equal(await page.locator('#cases button[aria-pressed="true"]').getAttribute("data-row"), String(i))
    await click('[data-mode="response"]')
    const bodies = (await page.locator("pre").allTextContents()).map(s => JSON.parse(s))
    assert.deepEqual(bodies,[snapshot.snapshot.parent[i].value,snapshot.snapshot.reference[i].value])
    await page.locator('#map button[tabindex="0"]').focus()
    await page.keyboard.press("ArrowRight")
  }
  assert.match(await text("#caseNumber"),/01 \/ 31/)
  await click('[data-filter="Fixed"]')
  await click("#prev")
  await click("#next")
  assert.match(await text("#caseNumber"), /13 \/ 31/)
  const [download] = await Promise.all([page.waitForEvent("download"), click("#export")])
  const exported = await readFile(await download.path(), "utf8")
  assert.deepEqual(JSON.parse(exported),snapshot.snapshot)
  const rendered = execFileSync(resolve(program), ["render"], {input:exported,encoding:"utf8"})
  assert.equal(rendered,await readFile(report,"utf8"))
  assert.deepEqual(errors,[])
  await ctx.close()
  console.log("Passed 22 widths, 31 body pairs, keyboard selection and byte-identical export replay offline")
} finally {
  await browser.close()
}
