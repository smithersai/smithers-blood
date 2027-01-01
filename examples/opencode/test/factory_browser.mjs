// Render with generate.py --factory ... --inventory ... before running.
// Only the bundled, local documents are opened. The native job graph never runs.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const files = process.argv.slice(2)
if (!files.length) throw new Error("Supply a generated OpenCode inspection page")
const { chromium } = createRequire(import.meta.url)("playwright")
const browser = await chromium.launch({
  headless: true, executablePath: process.env.CHROME_BIN || undefined,
  args: ["--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"],
})
try {
  const page = await browser.newPage({ offline: true, reducedMotion: "reduce" })
  const errors = []
  page.on("pageerror", e => errors.push(e.message))
  page.on("request", r => { if (!/^(file|data|blob):/.test(r.url())) errors.push(r.url()) })
  page.setDefaultTimeout(5000)
  const click = selector => page.locator(selector).click()
  const count = async n => assert.equal(await page.locator("#check-list .check:not([hidden])").count(), n)
  for (const file of files) {
    await page.goto(pathToFileURL(resolve(file)).href)
    const { checks, excluded, profile } = JSON.parse(await page.locator("#factory-data").textContent())
    const preparation = profile === "Workflow preparation"
    const matrix = preparation || profile === "Literal matrices"
    assert.equal(excluded.length, matrix ? 99 : 61)
    assert.equal(checks.length, preparation ? 346 : matrix ? 348 : 177)
    await page.locator("#factory-open").focus()
    await page.keyboard.press("Enter")
    assert.ok((await page.locator("#context .eyelabel").textContent()).includes(profile))
    await count(checks.length)
    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 850 })
      const overflow = await page.evaluate(() => [document.documentElement, ...document.querySelectorAll(
        "#factory-open,#drawer,#context,.check-tabs,#check-filter,.check summary"
      )].filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.id || n.tagName))
      assert.deepEqual(overflow, [], 'Overflow at ' + width)
    }
    await click('[data-check-scope="blocked"]')
    await count(preparation ? 313 : matrix ? 315 : 144)
    await page.locator("#check-reason").selectOption("matrix")
    await count(matrix ? 3 : 8)
    await click('[data-check-scope="pending"]')
    await count(33)
    await click('[data-check-scope="excluded"]')
    await count(excluded.length)
    const excludedItem = page.locator(".check.excluded").first()
    await excludedItem.locator("summary").click()
    assert.match(await excludedItem.locator("dl").textContent(), /Exclusion proof[a-f0-9]{64}/)
    if (matrix) {
      await click('[data-check-scope="all"]')
      const cell = checks.find(c => checks.some(x => x.source === c.source && x.job === c.job && x.matrix !== c.matrix))
      await page.locator("#check-query").fill(cell.matrix)
      await count(checks.filter(c => c.matrix === cell.matrix).length)
      const row = page.locator(".check:not([hidden])").filter({ hasText: cell.id.slice(0, 8) })
      assert.ok((await row.locator(".matrix-cell").textContent()).includes(cell.matrix.slice(0, 8)))
      await row.locator("summary").click()
      assert.ok((await row.locator("dl").textContent()).includes(cell.matrix))
    }
    await page.keyboard.press("Escape")
    assert.equal(await page.evaluate(() => document.activeElement.id), "factory-open")
    console.log(profile, checks.length + excluded.length, "entries verified offline")
  }
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
