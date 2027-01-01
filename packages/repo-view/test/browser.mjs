// Optional browser regression. Only the offline preview created by
// consumer.py is needed. No dev server or persistent browser profile.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const { chromium } = createRequire(import.meta.url)("playwright")
const [file, shots] = process.argv.slice(2)
if (!file) throw new Error("Expected an offline preview file")
const url = pathToFileURL(resolve(file)).href
const browser = await chromium.launch({
  headless: true,
  args: ["--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"],
})
try {
  const context = await browser.newContext({ offline: true, reducedMotion: "reduce", colorScheme: "light" })
  const page = await context.newPage()
  const errors = []
  page.on("pageerror", e => errors.push(e.message))
  page.on("request", req => { if (req.url().split("#")[0] !== url) errors.push(req.url()) })
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()) })
  page.setDefaultTimeout(5000)
  await page.goto(url)
  await page.evaluate(() => document.fonts.ready)
  const visible = async selector => assert.equal(await page.locator(selector).isVisible(), true, selector)
  const go = async selector => {
    await page.locator(selector).focus()
    await page.keyboard.press("Enter")
  }
  const shot = async label => {
    if (shots) await page.screenshot({ path: shots + "-" + label + ".png" })
  }
  const layout = async (width, choice) => {
    await page.setViewportSize({ width, height: 840 })
    const issues = await page.evaluate(() => {
      const elements = [document.documentElement, ...document.querySelectorAll(".rv-card,.rv-line,.rv-side,.rv-header,.rv-rail,.rv-hunk")]
      return elements.filter(el => el.scrollWidth > el.clientWidth + 1).map(el => [el.className,el.clientWidth,el.scrollWidth])
    })
    assert.deepEqual(issues, [], [choice,width].join(" "))
    assert.equal(await page.locator(".rv-pane:visible").count(), 1)
  }
  assert.equal(await page.locator("script,iframe,img,form,object,embed,link").count(), 0)
  assert.deepEqual(await page.evaluate(() => {
    const seen = new Set()
    const errors = []
    for (const el of document.querySelectorAll("[id]")) {
      if (seen.has(el.id)) errors.push(el.id)
      seen.add(el.id)
    }
    for (const a of document.links) if (!a.getAttribute("href")?.startsWith("#") || !seen.has(a.hash.slice(1))) errors.push(a.href)
    return errors
  }), [])
  const sizes = [1440,1200,1024,900,841,840,768,620,430,390,360,320]
  await visible("#rv-f0")
  assert.equal(await page.locator(".rv-selected:visible").count(),3)
  assert.equal(await page.getByRole("complementary", {name:"Annotation on line 11"}).count(),1)
  for (const width of sizes) {
    await layout(width, "source")
    if (width === 1200 || width === 390) await shot("source-" + width)
  }
  await layout(1200, "source")
  await go('h1 a')
  await visible("#rv-dir0")
  await page.locator("#rv-dir0").getByRole("link", {name:"examples/"}).click()
  await visible(".rv-pane:visible .rv-note")
  await page.getByRole("link", {name:"Parent directory"}).click()
  await visible("#rv-dir0")
  await go('.rv-nodes a[href="#rv-f0"]')
  await page.locator("#rv-f0").getByRole("link", { name: "workflows" }).click()
  await go('.rv-pane:visible a[href="#rv-f0"]')
  await visible("#rv-f0")
  await go('.rv-files > summary')
  assert.equal(await page.locator(".rv-nodes").isVisible(), false)
  await go('.rv-files > summary')
  await go('a[href="#rv-f0-L12"]')
  assert.equal(await page.locator(":target").getAttribute("id"), "rv-f0-L12")
  await visible("#rv-f0")
  await go('.rv-nodes a[href="#rv-f4"]')
  await visible("#rv-f4")
  assert.match(await page.locator("#rv-f4 .rv-source").textContent(), /<img src='outside\.png'>/)
  await go('.rv-nodes a[href="#rv-f5"]')
  await visible("#rv-f5 [role=status]")
  await go('a[href="#rv-changes"]')
  await visible("#rv-changes")
  assert.equal(await page.locator(".rv-diff article:visible").count(), 2)
  assert.equal(await page.locator(".rv-add:visible").count(), 5)
  assert.equal(await page.locator(".rv-del:visible").count(), 4)
  for (const width of sizes) {
    await layout(width, "diff")
    assert.equal(await page.locator(".rv-old.rv-same").first().isVisible(), await page.locator(".rv-diff").evaluate(el => el.clientWidth >= 670))
    if (width === 1200 || width === 390) await shot("diff-" + width)
  }
  await page.emulateMedia({ colorScheme: "dark" })
  await layout(1200, "dark")
  await shot("dark")
  assert.equal(await page.locator("body").evaluate(el=>getComputedStyle(el).backgroundColor), "rgb(23, 21, 24)")
  await go('.rv-add a[href="#rv-d0-5-new"]')
  await visible("#rv-changes")
  await go('.rv-nodes a[href="#rv-f0"]')
  await visible("#rv-f0")
  assert.deepEqual(errors, [])
  console.log("Offline Chromium passed all " + sizes.length + " viewport widths, keyboard navigation, split/stacked diff and dark mode")
} finally {
  await browser.close()
}
