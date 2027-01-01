// Optional local browser proof for the synthetic README page. No page scripts.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const { chromium } = createRequire(import.meta.url)("playwright")
const [file, prefix] = process.argv.slice(2)
if (!file) throw new Error("Expected the local README dashboard HTML file")
const browser = await chromium.launch({
  headless: true, executablePath: process.env.CHROME_BIN || undefined,
  args: ["--disable-background-networking", "--disable-sync", "--disable-component-update", "--no-first-run"],
})
try {
  for (const colorScheme of ["light", "dark"]) {
    const context = await browser.newContext({
      colorScheme, offline: true, javaScriptEnabled: false, reducedMotion: "reduce", serviceWorkers: "block",
    })
    const page = await context.newPage()
    const requested = []
    page.on("request", request => requested.push(request.url()))
    const local = pathToFileURL(resolve(file)).href
    await page.goto(local)
    page.setDefaultTimeout(2400)
    assert.equal(await page.locator("script, iframe, a, form, [src], [href]").count(), 0)
    assert.equal(await page.locator(".hero h2").innerText(), "Atlas 2.4")
    const details = page.locator("details")
    assert.equal(await details.count(), 6)
    for (const width of [1440, 1280, 1024, 850, 791, 790, 700, 621, 620, 480, 390, 360, 320]) {
      await page.setViewportSize({ width, height: 900 })
      if (prefix && [1280, 390].includes(width)) {
        // Capture one viewport after resetting scroll from the keyboard checks.
        // This avoids stitched screenshots reusing a previous scroll position.
        const height = await page.evaluate(() => {
          document.activeElement.blur()
          window.scrollTo(0, 0)
          return Math.ceil(document.querySelector("footer").getBoundingClientRect().bottom) + 2
        })
        await page.setViewportSize({ width, height })
        assert.equal(await page.locator("header.mast").count(), 1)
        assert.ok(await page.evaluate(() => document.querySelector("footer").getBoundingClientRect().bottom <= innerHeight && scrollY === 0))
        await page.screenshot({ path: prefix + "-" + colorScheme + "-" + width + ".png" })
        await page.setViewportSize({ width, height: 900 })
      }
      for (const summary of await details.locator("summary").all()) {
        await summary.focus()
        await page.keyboard.press("Enter")
      }
      assert.equal(await page.locator("details[open]").count(), 6)
      const overflow = await page.evaluate(() => [document.documentElement,
        ...document.querySelectorAll(".wrap, .hero, .panel, .facts, .row, details, summary, .item, dt, dd, .status, .entry")
      ].filter(node => node.scrollWidth > node.clientWidth + 1).map(node => node.className || node.tagName))
      assert.deepEqual(overflow, [], "Overflow at " + width + "px " + JSON.stringify(overflow))
      for (const summary of await details.locator("summary").all()) {
        await summary.focus()
        await page.keyboard.press("Space")
      }
      assert.equal(await page.locator("details[open]").count(), 0)
    }
    assert.deepEqual(requested, [local])
    console.log(colorScheme, "13 widths, 6 keyboard disclosures, only the local document loaded")
    await context.close()
  }
} finally {
  await browser.close()
}
